"""Registry rules: duplicate codes, validation, idempotency."""

from tests.conftest import SEED_ORG_ID


def _agent_body(code="AGT-007"):
    return {"agent_code": code, "name": "Muse Test", "department": "Engineering",
            "role": "Test Engineer", "provider": "muse",
            "capabilities": ["testing"], "permissions": {}}


def test_register_new_agent_ok(client, headers):
    resp = client.post("/api/v1/agents", json=_agent_body(), headers=headers)
    assert resp.status_code == 201
    assert resp.json()["operational_status"] == "IDLE"
    assert resp.json()["agent_code"] == "AGT-007"


def test_duplicate_agent_code_same_org_rejected(client, headers):
    resp = client.post("/api/v1/agents", json=_agent_body("AGT-002"), headers=headers)
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "DUPLICATE_AGENT_CODE"


def test_same_agent_code_other_org_allowed(client, headers, other_org):
    other_headers = {"X-Organization-Id": other_org["id"]}
    resp = client.post("/api/v1/agents", json=_agent_body("AGT-002"),
                       headers=other_headers)
    assert resp.status_code == 201
    assert resp.json()["organization_id"] == other_org["id"]


def test_invalid_agent_code_rejected_as_400(client, headers):
    resp = client.post("/api/v1/agents", json=_agent_body("CODER-1"), headers=headers)
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


def test_idempotency_key_replays_same_result(client, headers):
    key_headers = dict(headers, **{"Idempotency-Key": "reg-001"})
    first = client.post("/api/v1/agents", json=_agent_body("AGT-008"),
                        headers=key_headers)
    second = client.post("/api/v1/agents", json=_agent_body("AGT-008"),
                         headers=key_headers)
    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    # Only one AGT-008 exists: the replay did not re-execute.
    items = client.get("/api/v1/agents", headers=headers).json()["items"]
    assert sum(1 for a in items if a["agent_code"] == "AGT-008") == 1


def test_idempotency_key_with_different_body_conflicts(client, headers):
    key_headers = dict(headers, **{"Idempotency-Key": "reg-002"})
    assert client.post("/api/v1/agents", json=_agent_body("AGT-009"),
                       headers=key_headers).status_code == 201
    other = _agent_body("AGT-010")
    resp = client.post("/api/v1/agents", json=other, headers=key_headers)
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
