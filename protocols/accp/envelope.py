"""ACCP/1.0 envelope — Phase 4 (SPEC-1.0 S2).

The 9 mandatory envelope fields, copied exactly from SPEC-1.0 S2
p.5 (field names are the spec's, never invented):

    protocol, message_id, correlation_id, idempotency_key,
    from, to, type, payload, created_at

Two further fields exist in the spec's example but are NOT among
the 9 always-mandatory fields:
- task_id: mandatory per message type (all types except a general
  SYSTEM_ALERT), optional otherwise — see types.TASK_ID_REQUIRED.
- requires_ack: optional; defaults per type (TASK_ASSIGN and
  APPROVAL_REQUEST default true) — see types.REQUIRES_ACK_DEFAULT.

Rules (SPEC-1.0 S2):
- protocol must be exactly "ACCP/1.0"; anything else is a version
  error (400 VERSION_ERROR).
- message_id is globally unique per physical message; a resend
  carries a NEW message_id and the SAME idempotency_key.
- idempotency_key is unique per logical message inside the
  organization; a repeat means "the same message", handled once
  (see idempotency.py).
- from / to are registered identities only: ORCHESTRATOR, an
  AGT-xxx agent code, or HUMAN. An unknown identity is rejected.
- created_at is UTC ISO-8601.
- payload is a structured object; it must never contain secrets,
  system instructions, or direct state-change commands (SPEC-1.0
  S2: payload text never changes a rule or a permission).

A missing field, a wrong type, or a wrong version is 400 and
nothing is routed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from apps.api.errors import ApiError
from protocols.accp.types import (REQUIRES_ACK_DEFAULT, MessageType,
                                  PayloadValidationError, TASK_ID_REQUIRED,
                                  validate_payload)

PROTOCOL_VERSION = "ACCP/1.0"

# The 9 mandatory fields, exactly as SPEC-1.0 S2 names them.
MANDATORY_FIELDS = (
    "protocol",
    "message_id",
    "correlation_id",
    "idempotency_key",
    "from",
    "to",
    "type",
    "payload",
    "created_at",
)

MESSAGE_ID_RE = re.compile(r"^MSG-.+")
AGENT_CODE_RE = re.compile(r"^AGT-\d{3}$")

# Registered non-agent identities.
ORCHESTRATOR = "ORCHESTRATOR"
HUMAN = "HUMAN"


def _is_identity(value: str) -> bool:
    return (value in (ORCHESTRATOR, HUMAN)
            or bool(AGENT_CODE_RE.match(value or "")))


def _parse_created_at(value):
    if not isinstance(value, str):
        raise ApiError(400, "VALIDATION_ERROR",
                       "created_at must be an ISO-8601 UTC timestamp string.",
                       {"field": "created_at"})
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ApiError(400, "VALIDATION_ERROR",
                       "created_at must be an ISO-8601 UTC timestamp.",
                       {"field": "created_at", "value": value})
    if dt.tzinfo is None:
        raise ApiError(400, "VALIDATION_ERROR",
                       "created_at must carry a timezone (UTC, Z).",
                       {"field": "created_at"})
    return value


@dataclass(frozen=True)
class AccpEnvelope:
    """A validated ACCP/1.0 message envelope."""

    protocol: str
    message_id: str
    correlation_id: str
    idempotency_key: str
    sender: str  # "from" is a Python keyword; the wire name is "from"
    recipient: str  # wire name "to"
    type: MessageType
    payload: dict
    created_at: str
    task_id: str | None = None
    requires_ack: bool = False

    def to_wire(self) -> dict:
        """The envelope exactly as it travels on the wire / is stored."""
        out = {
            "protocol": self.protocol,
            "message_id": self.message_id,
            "correlation_id": self.correlation_id,
            "idempotency_key": self.idempotency_key,
            "from": self.sender,
            "to": self.recipient,
            "type": self.type.value,
            "payload": dict(self.payload),
            "created_at": self.created_at,
        }
        if self.task_id is not None:
            out["task_id"] = self.task_id
        out["requires_ack"] = self.requires_ack
        return out

    @classmethod
    def from_wire(cls, raw: dict, known_agents: set[str] | None = None) -> "AccpEnvelope":
        """Validate a raw dict into an envelope. Raises ApiError 400
        on the first problem; nothing is routed on failure."""
        if not isinstance(raw, dict):
            raise ApiError(400, "VALIDATION_ERROR",
                           "ACCP message body must be a JSON object.", {})
        for name in MANDATORY_FIELDS:
            if name not in raw or raw[name] is None:
                raise ApiError(400, "VALIDATION_ERROR",
                               f"Missing mandatory envelope field: {name}.",
                               {"field": name})
            if name in ("protocol", "message_id", "correlation_id",
                        "idempotency_key", "from", "to", "type", "created_at"):
                if not isinstance(raw[name], str) or not raw[name].strip():
                    raise ApiError(400, "VALIDATION_ERROR",
                                   f"Envelope field {name} must be a non-empty string.",
                                   {"field": name})
        if raw["protocol"] != PROTOCOL_VERSION:
            raise ApiError(400, "VERSION_ERROR",
                           f"Unsupported protocol version: {raw['protocol']!r}. "
                           f"This version accepts only {PROTOCOL_VERSION}.",
                           {"protocol": raw["protocol"],
                            "supported": PROTOCOL_VERSION})
        if not MESSAGE_ID_RE.match(raw["message_id"]):
            raise ApiError(400, "VALIDATION_ERROR",
                           "message_id must start with 'MSG-'.",
                           {"field": "message_id"})
        for side in ("from", "to"):
            if not _is_identity(raw[side]):
                raise ApiError(400, "VALIDATION_ERROR",
                               f"Unknown identity in '{side}': {raw[side]!r}. "
                               "Identities are ORCHESTRATOR, AGT-xxx or HUMAN.",
                               {"field": side})
        if known_agents is not None:
            for side in ("from", "to"):
                ident = raw[side]
                if (AGENT_CODE_RE.match(ident) and ident not in known_agents):
                    raise ApiError(400, "VALIDATION_ERROR",
                                   f"Unknown agent identity in '{side}': {ident!r}.",
                                   {"field": side})
        try:
            msg_type = MessageType(raw["type"])
        except ValueError:
            raise ApiError(400, "UNKNOWN_MESSAGE_TYPE",
                           f"Unknown ACCP message type: {raw['type']!r}.",
                           {"type": raw["type"],
                            "known_types": [t.value for t in MessageType]})
        _parse_created_at(raw["created_at"])
        if not isinstance(raw["payload"], dict):
            raise ApiError(400, "VALIDATION_ERROR",
                           "payload must be a JSON object.",
                           {"field": "payload"})
        task_id = raw.get("task_id")
        if task_id is not None and (not isinstance(task_id, str)
                                    or not task_id.strip()):
            raise ApiError(400, "VALIDATION_ERROR",
                           "task_id must be a non-empty string when present.",
                           {"field": "task_id"})
        if TASK_ID_REQUIRED[msg_type] and not task_id:
            raise ApiError(400, "VALIDATION_ERROR",
                           f"task_id is required for {msg_type.value}.",
                           {"field": "task_id", "type": msg_type.value})
        try:
            payload = validate_payload(msg_type, raw["payload"])
        except PayloadValidationError as exc:
            raise ApiError(400, "VALIDATION_ERROR", str(exc),
                           {"type": msg_type.value})
        requires_ack = raw.get("requires_ack")
        if requires_ack is None:
            requires_ack = REQUIRES_ACK_DEFAULT[msg_type]
        if not isinstance(requires_ack, bool):
            raise ApiError(400, "VALIDATION_ERROR",
                           "requires_ack must be true/false.",
                           {"field": "requires_ack"})
        return cls(protocol=raw["protocol"], message_id=raw["message_id"],
                   correlation_id=raw["correlation_id"],
                   idempotency_key=raw["idempotency_key"],
                   sender=raw["from"], recipient=raw["to"],
                   type=msg_type, payload=payload,
                   created_at=raw["created_at"], task_id=task_id,
                   requires_ack=requires_ack)
