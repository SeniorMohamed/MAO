"""ACCP/1.0 idempotency / replay — Phase 4 (SPEC-1.0 S2 + S4/S5).

Rule: same idempotency key + same body -> the same result, no
duplicate side effect. Same key + different body -> 409
IDEMPOTENCY_CONFLICT.

Keys live in activity_log (migration 001 indexes
(organization_id, idempotency_key)): every routed ACCP message is
recorded as an ACCP_MESSAGE_SENT event carrying its idempotency
key and a SHA-256 of the envelope body. A replay is detected by
scanning that log — no second table, no second source of truth.
The in-memory Store also keeps the delivered message rows so a
replay can return the original result verbatim.

This is the envelope-level replay guard. The HTTP Idempotency-Key
header on the POST is a second, endpoint-scoped layer handled by
Store.idempotency_check (same rule, same 409) — see the router.
"""

from __future__ import annotations

import hashlib
import json

from apps.api.errors import ApiError

SENT_EVENT = "ACCP_MESSAGE_SENT"


def body_hash(envelope_wire: dict) -> str:
    """Stable hash of the envelope body. message_id and created_at
    are excluded: a resend carries a NEW message_id (and may be
    re-stamped), while the SAME idempotency_key marks it the same
    logical message. What defines "same body" is the routing +
    content: protocol, correlation, from, to, type, task_id,
    payload, requires_ack."""
    body = {k: v for k, v in envelope_wire.items()
            if k not in ("message_id", "created_at")}
    return hashlib.sha256(
        json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


def find_replay(store, org_id: str, idempotency_key: str,
                envelope_wire: dict) -> dict | None:
    """Return the originally delivered message (wire dict) if this
    logical message was already processed, else None. Raises 409
    when the key was used with a different body."""
    wanted = body_hash(envelope_wire)
    for event in store.activity_log:
        if (event.get("organization_id") != org_id
                or event.get("event_type") != SENT_EVENT
                or event.get("idempotency_key") != idempotency_key):
            continue
        payload = event.get("payload") or {}
        if payload.get("body_hash") != wanted:
            raise ApiError(409, "IDEMPOTENCY_CONFLICT",
                           "idempotency_key was already used with a different message body.",
                           {"idempotency_key": idempotency_key})
        original_id = payload.get("message_id")
        original = store.accp_messages.get(original_id or "")
        if original is not None and original.get("organization_id") == org_id:
            return dict(original["wire"])
        return None
    return None
