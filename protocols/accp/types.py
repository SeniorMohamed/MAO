"""ACCP/1.0 message types — Phase 4 (SPEC-1.0 S2).

The 10 message types, frozen in the spec. A new type needs a spec
change, never a runtime invention. Each type carries the payload
schema the spec table requires (fields listed in SPEC-1.0 S2 p.6,
copied verbatim; Arabic blocker types mapped to the English
canonical values used everywhere else in this repo).

Payload text is data, never instructions: nothing in a payload
changes a rule, a permission or a task state directly. State
changes go through the Task Engine (core/task-engine/service.py);
permission decisions belong to the Policy Engine (Phase 5).
"""

from __future__ import annotations

from enum import Enum


class MessageType(str, Enum):
    TASK_ASSIGN = "TASK_ASSIGN"
    TASK_ACK = "TASK_ACK"
    TASK_PROGRESS = "TASK_PROGRESS"
    TASK_HANDOFF = "TASK_HANDOFF"
    TASK_BLOCKED = "TASK_BLOCKED"
    TASK_COMPLETED = "TASK_COMPLETED"
    REVIEW_REQUEST = "REVIEW_REQUEST"
    APPROVAL_REQUEST = "APPROVAL_REQUEST"
    AGENT_HELP = "AGENT_HELP"
    SYSTEM_ALERT = "SYSTEM_ALERT"


# Blocker vocabulary (SPEC-1.0 S2): info / approval / external
# failure / execution failure / waiting for another agent. Arabic
# spellings from the spec are accepted as aliases and normalised.
BLOCKER_TYPES = {
    "info": "info",
    "approval": "approval",
    "external_failure": "external_failure",
    "execution_failure": "execution_failure",
    "waiting_agent": "waiting_agent",
    "معلومة": "info",
    "اعتماد": "approval",
    "عطل خارجي": "external_failure",
    "فشل تنفيذ": "execution_failure",
    "انتظار وكيل": "waiting_agent",
}

ALERT_SEVERITIES = {"info", "warning", "critical"}

# Required payload fields per type, exactly as SPEC-1.0 S2 p.6.
# Optional fields are listed separately and validated only when
# present (wrong type on an optional field is still a 400).
#
# Notes on two fields where the spec's table and the envelope
# interact:
# - TASK_ASSIGN.lease_until: required on the DELIVERED message, but
#   the authoritative value comes from the Task Engine lease
#   (15 min), never from the sender. A sender-supplied value is
#   overwritten by the Orchestrator; see service.py.
# - TASK_COMPLETED: the spec requires artifact_refs[] +
#   result_summary + evidence. result_ref is accepted as an
#   optional alias (the Task Engine stores it) but is not required.
PAYLOAD_SCHEMAS: dict[MessageType, dict[str, dict]] = {
    MessageType.TASK_ASSIGN: {
        "required": {
            "instructions": str,
            "acceptance_criteria": list,
            "priority": int,
        },
        "optional": {
            "lease_until": str,
        },
    },
    MessageType.TASK_ACK: {
        "required": {
            "in_reply_to": str,
            "accepted": bool,
        },
        "optional": {
            "reason": str,
        },
    },
    MessageType.TASK_PROGRESS: {
        "required": {
            "summary": str,
            "last_action": str,
        },
        "optional": {
            "percent": (int, float),
        },
    },
    MessageType.TASK_HANDOFF: {
        "required": {
            "artifact_refs": list,
            "summary": str,
            "evidence": (str, list),
        },
        "optional": {},
    },
    MessageType.TASK_BLOCKED: {
        "required": {
            "blocker_type": str,
            "reason": str,
        },
        "optional": {
            "unblock_hint": str,
        },
    },
    MessageType.TASK_COMPLETED: {
        "required": {
            "artifact_refs": list,
            "result_summary": str,
            "evidence": (str, list),
        },
        "optional": {
            "result_ref": str,
        },
    },
    MessageType.REVIEW_REQUEST: {
        "required": {
            "artifact_refs": list,
            "acceptance_criteria": list,
        },
        "optional": {},
    },
    MessageType.APPROVAL_REQUEST: {
        "required": {
            "action": str,
            "target_resource": str,
            "level": int,
            "expires_at": str,
        },
        "optional": {
            "qa_verdict": str,
        },
    },
    MessageType.AGENT_HELP: {
        "required": {
            "needed_capability": str,
            "question": str,
            "context_refs": list,
        },
        "optional": {},
    },
    MessageType.SYSTEM_ALERT: {
        "required": {
            "severity": str,
            "subject": str,
            "detail": str,
        },
        "optional": {},
    },
}

# task_id is mandatory for every type except a general SYSTEM_ALERT
# (SPEC-1.0 S2: "mandatory in all task / review / approval / help
# types, optional only in a general SYSTEM_ALERT").
TASK_ID_REQUIRED: dict[MessageType, bool] = {
    MessageType.TASK_ASSIGN: True,
    MessageType.TASK_ACK: True,
    MessageType.TASK_PROGRESS: True,
    MessageType.TASK_HANDOFF: True,
    MessageType.TASK_BLOCKED: True,
    MessageType.TASK_COMPLETED: True,
    MessageType.REVIEW_REQUEST: True,
    MessageType.APPROVAL_REQUEST: True,
    MessageType.AGENT_HELP: True,
    MessageType.SYSTEM_ALERT: False,
}

# Types that require an acknowledgement (requires_ack=true by
# default). TASK_ASSIGN always does; everything else defaults to
# False unless the sender explicitly sets requires_ack=true.
REQUIRES_ACK_DEFAULT: dict[MessageType, bool] = {
    MessageType.TASK_ASSIGN: True,
    MessageType.TASK_ACK: False,
    MessageType.TASK_PROGRESS: False,
    MessageType.TASK_HANDOFF: False,
    MessageType.TASK_BLOCKED: False,
    MessageType.TASK_COMPLETED: False,
    MessageType.REVIEW_REQUEST: False,
    MessageType.APPROVAL_REQUEST: True,
    MessageType.AGENT_HELP: False,
    MessageType.SYSTEM_ALERT: False,
}


class PayloadValidationError(ValueError):
    """A payload fails its type's schema. Converted to 400."""


def validate_payload(msg_type: MessageType, payload: dict) -> dict:
    """Validate a payload against its type's schema. Returns a
    normalised copy (blocker_type / severity normalised). Raises
    PayloadValidationError on the first problem found."""
    if not isinstance(payload, dict):
        raise PayloadValidationError("payload must be a JSON object.")
    schema = PAYLOAD_SCHEMAS[msg_type]
    for field, expected in schema["required"].items():
        if field not in payload or payload[field] is None:
            raise PayloadValidationError(
                f"payload.{field} is required for {msg_type.value}.")
        _check_type(msg_type, field, payload[field], expected)
    for field, expected in schema["optional"].items():
        if field in payload and payload[field] is not None:
            _check_type(msg_type, field, payload[field], expected)
    out = dict(payload)
    if msg_type is MessageType.TASK_BLOCKED:
        raw = out["blocker_type"]
        if raw not in BLOCKER_TYPES:
            raise PayloadValidationError(
                f"payload.blocker_type must be one of "
                f"{sorted(set(BLOCKER_TYPES))}; got {raw!r}.")
        out["blocker_type"] = BLOCKER_TYPES[raw]
    if msg_type is MessageType.SYSTEM_ALERT:
        if out["severity"] not in ALERT_SEVERITIES:
            raise PayloadValidationError(
                f"payload.severity must be one of "
                f"{sorted(ALERT_SEVERITIES)}; got {out['severity']!r}.")
    if msg_type is MessageType.TASK_ACK and not isinstance(
            out["accepted"], bool):
        raise PayloadValidationError("payload.accepted must be true/false.")
    if msg_type is MessageType.TASK_PROGRESS and "percent" in out:
        if not 0 <= out["percent"] <= 100:
            raise PayloadValidationError(
                "payload.percent must be between 0 and 100.")
    if msg_type is MessageType.APPROVAL_REQUEST:
        if not 1 <= out["level"] <= 3:
            raise PayloadValidationError(
                "payload.level must be 1, 2 or 3.")
    return out


def _check_type(msg_type: MessageType, field: str, value, expected) -> None:
    # bool is a subclass of int: reject booleans where an int is wanted.
    if expected is int and isinstance(value, bool):
        raise PayloadValidationError(
            f"payload.{field} must be an integer for {msg_type.value}.")
    if not isinstance(value, expected):
        want = ("/".join(t.__name__ for t in expected)
                if isinstance(expected, tuple) else expected.__name__)
        raise PayloadValidationError(
            f"payload.{field} must be {want} for {msg_type.value}; "
            f"got {type(value).__name__}.")
