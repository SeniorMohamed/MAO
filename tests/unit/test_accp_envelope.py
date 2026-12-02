"""Unit: ACCP/1.0 envelope validation (Phase 4, SPEC-1.0 S2).

The 9 mandatory fields, copied exactly from the spec:
protocol, message_id, correlation_id, idempotency_key, from, to,
type, payload, created_at. Missing / wrong field or version -> 400
and nothing is routed.
"""

import copy

import pytest

from apps.api.errors import ApiError
from protocols.accp.envelope import (MANDATORY_FIELDS, AccpEnvelope,
                                     PROTOCOL_VERSION)
from protocols.accp.types import MessageType

VALID = {
    "protocol": "ACCP/1.0",
    "message_id": "MSG-00000000-0000-4000-8000-000000000001",
    "correlation_id": "PRJ-pilot",
    "idempotency_key": "key-001",
    "from": "ORCHESTRATOR",
    "to": "AGT-002",
    "type": "TASK_ASSIGN",
    "task_id": "TSK-00000000-0000-4000-8000-000000000001",
    "payload": {
        "instructions": "Build the endpoint.",
        "acceptance_criteria": ["tests pass"],
        "priority": 3,
    },
    "requires_ack": True,
    "created_at": "2026-12-02T00:00:00Z",
}

KNOWN = {"AGT-001", "AGT-002", "AGT-003", "AGT-004", "AGT-005", "AGT-006"}


def valid(**overrides):
    raw = copy.deepcopy(VALID)
    raw.update(overrides)
    return raw


def test_valid_envelope_parses():
    env = AccpEnvelope.from_wire(valid(), KNOWN)
    assert env.protocol == PROTOCOL_VERSION
    assert env.message_id == VALID["message_id"]
    assert env.sender == "ORCHESTRATOR"
    assert env.recipient == "AGT-002"
    assert env.type is MessageType.TASK_ASSIGN
    assert env.task_id == VALID["task_id"]
    assert env.requires_ack is True
    wire = env.to_wire()
    assert wire["from"] == "ORCHESTRATOR"
    assert wire["to"] == "AGT-002"
    assert wire["type"] == "TASK_ASSIGN"


def test_nine_mandatory_fields_listed():
    assert tuple(MANDATORY_FIELDS) == (
        "protocol", "message_id", "correlation_id", "idempotency_key",
        "from", "to", "type", "payload", "created_at")


@pytest.mark.parametrize("field", MANDATORY_FIELDS)
def test_each_missing_mandatory_field_rejected(field):
    raw = valid()
    del raw[field]
    with pytest.raises(ApiError) as exc:
        AccpEnvelope.from_wire(raw, KNOWN)
    assert exc.value.status == 400
    assert exc.value.code == "VALIDATION_ERROR"
    assert field in exc.value.message


@pytest.mark.parametrize("field", MANDATORY_FIELDS)
def test_each_null_mandatory_field_rejected(field):
    raw = valid()
    raw[field] = None
    with pytest.raises(ApiError) as exc:
        AccpEnvelope.from_wire(raw, KNOWN)
    assert exc.value.status == 400


@pytest.mark.parametrize("field,bad", [
    ("protocol", 1), ("message_id", 1), ("correlation_id", 1),
    ("idempotency_key", 1), ("from", 1), ("to", 1), ("type", 1),
    ("created_at", 1), ("payload", "not-an-object"),
    ("payload", ["not", "an", "object"]),
])
def test_each_wrong_type_rejected(field, bad):
    raw = valid()
    raw[field] = bad
    with pytest.raises(ApiError) as exc:
        AccpEnvelope.from_wire(raw, KNOWN)
    assert exc.value.status == 400


def test_wrong_protocol_version_rejected():
    raw = valid(protocol="ACCP/2.0")
    with pytest.raises(ApiError) as exc:
        AccpEnvelope.from_wire(raw, KNOWN)
    assert exc.value.status == 400
    assert exc.value.code == "VERSION_ERROR"


def test_unknown_message_type_rejected():
    raw = valid(type="TASK_EXPLODE")
    with pytest.raises(ApiError) as exc:
        AccpEnvelope.from_wire(raw, KNOWN)
    assert exc.value.status == 400
    assert exc.value.code == "UNKNOWN_MESSAGE_TYPE"


def test_unknown_identity_rejected():
    for side in ("from", "to"):
        raw = valid(**{side: "SOMEONE-ELSE"})
        with pytest.raises(ApiError) as exc:
            AccpEnvelope.from_wire(raw, KNOWN)
        assert exc.value.status == 400


def test_unknown_agent_code_rejected():
    raw = valid(to="AGT-999")
    with pytest.raises(ApiError) as exc:
        AccpEnvelope.from_wire(raw, KNOWN)
    assert exc.value.status == 400


def test_bad_message_id_format_rejected():
    raw = valid(message_id="not-a-msg-id")
    with pytest.raises(ApiError) as exc:
        AccpEnvelope.from_wire(raw, KNOWN)
    assert exc.value.status == 400


def test_bad_created_at_rejected():
    for bad in ("yesterday", "2026-12-02", "2026-13-02T00:00:00Z"):
        raw = valid(created_at=bad)
        with pytest.raises(ApiError) as exc:
            AccpEnvelope.from_wire(raw, KNOWN)
        assert exc.value.status == 400


def test_task_id_required_per_type():
    # TASK_ASSIGN without task_id -> 400.
    raw = valid()
    del raw["task_id"]
    with pytest.raises(ApiError) as exc:
        AccpEnvelope.from_wire(raw, KNOWN)
    assert exc.value.status == 400
    # A general SYSTEM_ALERT without task_id is valid.
    alert = valid(type="SYSTEM_ALERT", to="ORCHESTRATOR",
                  **{"from": "AGT-002"})
    del alert["task_id"]
    alert["payload"] = {"severity": "info", "subject": "s",
                        "detail": "d"}
    env = AccpEnvelope.from_wire(alert, KNOWN)
    assert env.type is MessageType.SYSTEM_ALERT
    assert env.task_id is None


def test_requires_ack_defaults():
    assert AccpEnvelope.from_wire(valid(), KNOWN).requires_ack is True
    progress = valid(type="TASK_PROGRESS", **{"from": "AGT-002"},
                     to="ORCHESTRATOR")
    progress["payload"] = {"summary": "half done", "last_action": "test"}
    del progress["requires_ack"]  # default applies only when absent
    assert AccpEnvelope.from_wire(progress, KNOWN).requires_ack is False


def test_payload_schema_enforced_per_type():
    # TASK_ASSIGN missing instructions.
    raw = valid(payload={"acceptance_criteria": [], "priority": 3})
    with pytest.raises(ApiError) as exc:
        AccpEnvelope.from_wire(raw, KNOWN)
    assert exc.value.status == 400
    # TASK_COMPLETED needs result_summary (spec), not just a ref.
    done = valid(type="TASK_COMPLETED", **{"from": "AGT-002"},
                 to="ORCHESTRATOR")
    done["payload"] = {"artifact_refs": [], "evidence": []}
    with pytest.raises(ApiError) as exc:
        AccpEnvelope.from_wire(done, KNOWN)
    assert exc.value.status == 400
    done["payload"]["result_summary"] = "done"
    assert AccpEnvelope.from_wire(done, KNOWN).type is MessageType.TASK_COMPLETED
    # APPROVAL_REQUEST needs action + target_resource + level + expires_at.
    appr = valid(type="APPROVAL_REQUEST", to="HUMAN")
    appr["payload"] = {"action": "deploy"}
    with pytest.raises(ApiError) as exc:
        AccpEnvelope.from_wire(appr, KNOWN)
    assert exc.value.status == 400
    appr["payload"] = {"action": "deploy", "target_resource": "task:x",
                       "level": 2, "expires_at": "2026-12-03T00:00:00Z"}
    assert AccpEnvelope.from_wire(appr, KNOWN).type is MessageType.APPROVAL_REQUEST
    # Bad blocker_type / severity.
    blocked = valid(type="TASK_BLOCKED", **{"from": "AGT-002"},
                    to="ORCHESTRATOR")
    blocked["payload"] = {"blocker_type": "mystery", "reason": "stuck"}
    with pytest.raises(ApiError):
        AccpEnvelope.from_wire(blocked, KNOWN)
    blocked["payload"]["blocker_type"] = "waiting_agent"
    assert AccpEnvelope.from_wire(blocked, KNOWN).type is MessageType.TASK_BLOCKED
    alert = valid(type="SYSTEM_ALERT", **{"from": "AGT-002"},
                  to="ORCHESTRATOR")
    alert["payload"] = {"severity": "panic", "subject": "s", "detail": "d"}
    with pytest.raises(ApiError):
        AccpEnvelope.from_wire(alert, KNOWN)


def test_non_object_body_rejected():
    with pytest.raises(ApiError) as exc:
        AccpEnvelope.from_wire(["not", "an", "object"], KNOWN)
    assert exc.value.status == 400
