"""Unit: ACCP/1.0 Orchestrator-only routing (Phase 4, SPEC-1.0 S2).

Rule: every message routes through the Orchestrator. Agent -> agent
is REJECTED (no direct agent-to-agent messages, ever), as are
agent -> HUMAN and HUMAN -> agent. Agent <-> Orchestrator and
Orchestrator -> HUMAN / HUMAN -> Orchestrator are accepted.
Unknown message types are rejected at envelope validation.
"""

import copy

import pytest

from apps.api.errors import ApiError
from protocols.accp.envelope import AccpEnvelope
from protocols.accp.router import route

KNOWN = {"AGT-001", "AGT-002", "AGT-003", "AGT-004", "AGT-005", "AGT-006"}

BASE = {
    "protocol": "ACCP/1.0",
    "message_id": "MSG-00000000-0000-4000-8000-000000000001",
    "correlation_id": "PRJ-pilot",
    "idempotency_key": "key-001",
    "from": "ORCHESTRATOR",
    "to": "AGT-002",
    "type": "TASK_ASSIGN",
    "task_id": "TSK-00000000-0000-4000-8000-000000000001",
    "payload": {"instructions": "Do it.", "acceptance_criteria": [],
                "priority": 3},
    "created_at": "2026-12-02T00:00:00Z",
}


def env(**overrides):
    raw = copy.deepcopy(BASE)
    raw.update(overrides)
    return AccpEnvelope.from_wire(raw, KNOWN)


@pytest.mark.parametrize("sender,recipient", [
    ("AGT-002", "ORCHESTRATOR"),   # agent -> Orchestrator
    ("ORCHESTRATOR", "AGT-002"),   # Orchestrator -> agent
    ("ORCHESTRATOR", "HUMAN"),     # Orchestrator -> human (approvals)
    ("HUMAN", "ORCHESTRATOR"),     # human -> Orchestrator
])
def test_valid_routes_accepted(sender, recipient):
    raw = copy.deepcopy(BASE)
    raw["from"] = sender
    raw["to"] = recipient
    if sender.startswith("AGT-"):
        raw["type"] = "TASK_PROGRESS"
        raw["payload"] = {"summary": "ok", "last_action": "work"}
    elif recipient == "HUMAN":
        raw["type"] = "APPROVAL_REQUEST"
        raw["payload"] = {"action": "deploy", "target_resource": "task:x",
                          "level": 2,
                          "expires_at": "2026-12-03T00:00:00Z"}
    elif sender == "HUMAN":
        raw["type"] = "SYSTEM_ALERT"
        raw["payload"] = {"severity": "info", "subject": "s", "detail": "d"}
        raw.pop("task_id", None)
    assert route(env(**raw)) == "accepted"


@pytest.mark.parametrize("sender,recipient", [
    ("AGT-002", "AGT-003"),  # agent -> agent: never
    ("AGT-002", "AGT-006"),  # agent -> QA directly: never
    ("AGT-002", "HUMAN"),    # agent -> human directly: never
    ("HUMAN", "AGT-002"),    # human -> agent directly: never
])
def test_direct_routes_rejected(sender, recipient):
    raw = copy.deepcopy(BASE)
    raw["from"] = sender
    raw["to"] = recipient
    raw["type"] = "AGENT_HELP"
    raw["payload"] = {"needed_capability": "review",
                      "question": "Can you help?",
                      "context_refs": []}
    with pytest.raises(ApiError) as exc:
        route(env(**raw))
    assert exc.value.status == 403
    assert exc.value.code == "DIRECT_AGENT_MESSAGE_FORBIDDEN"


def test_unknown_type_rejected_before_routing():
    raw = copy.deepcopy(BASE)
    raw["type"] = "TASK_TELEPORT"
    with pytest.raises(ApiError) as exc:
        AccpEnvelope.from_wire(raw, KNOWN)
    assert exc.value.status == 400
    assert exc.value.code == "UNKNOWN_MESSAGE_TYPE"


def test_api_rejects_agent_to_agent_message(client, headers):
    """Same rule, enforced at the HTTP layer: 403, nothing routed."""
    raw = copy.deepcopy(BASE)
    raw["from"] = "AGT-002"
    raw["to"] = "AGT-003"
    raw["type"] = "AGENT_HELP"
    raw["payload"] = {"needed_capability": "review",
                      "question": "Can you help?",
                      "context_refs": []}
    resp = client.post("/api/v1/accp/messages", json=raw,
                       headers={**headers, "X-Actor-Agent": "AGT-002"})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "DIRECT_AGENT_MESSAGE_FORBIDDEN"
    # Nothing routed: the sender's inbox is empty.
    inbox = client.get("/api/v1/accp/messages",
                       headers={**headers, "X-Actor-Agent": "AGT-002"})
    assert inbox.status_code == 200
    assert inbox.json()["items"] == []


def test_api_rejects_envelope_with_missing_field(client, headers):
    raw = copy.deepcopy(BASE)
    del raw["idempotency_key"]
    resp = client.post("/api/v1/accp/messages", json=raw,
                       headers={**headers, "X-Actor-Role": "orchestrator"})
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


def test_api_rejects_sender_mismatch(client, headers):
    """The envelope 'from' must match the caller (403)."""
    raw = copy.deepcopy(BASE)  # from ORCHESTRATOR
    resp = client.post("/api/v1/accp/messages", json=raw,
                       headers={**headers, "X-Actor-Agent": "AGT-002"})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "FORBIDDEN"
