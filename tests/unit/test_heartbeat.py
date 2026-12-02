"""Heartbeat: last_seen_at updates, status stays derived (never settable)."""

from tests.conftest import SEED_ORG_ID


def test_heartbeat_sets_last_seen(client, headers):
    before = client.get("/api/v1/agents/AGT-002/status", headers=headers).json()
    assert before["last_seen_at"] is None
    resp = client.post("/api/v1/agents/AGT-002/heartbeat", json={}, headers=headers)
    assert resp.status_code == 200
    assert resp.json()["last_seen_at"] is not None
    after = client.get("/api/v1/agents/AGT-002/status", headers=headers).json()
    assert after["last_seen_at"] == resp.json()["last_seen_at"]
    # Heartbeat does not change operational status by itself.
    assert after["operational_status"] == "IDLE"


def test_heartbeat_unknown_agent_is_404(client, headers):
    resp = client.post("/api/v1/agents/AGT-999/heartbeat", json={}, headers=headers)
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "NOT_FOUND"


def test_heartbeat_by_uuid_works(client, headers):
    agent_id = client.get("/api/v1/agents/AGT-004", headers=headers).json()["id"]
    resp = client.post(f"/api/v1/agents/{agent_id}/heartbeat", json={}, headers=headers)
    assert resp.status_code == 200
    assert resp.json()["agent_code"] == "AGT-004"
