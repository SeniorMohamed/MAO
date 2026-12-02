"""Agents registry API: the seeded 6 agents and registration rules."""

from tests.conftest import SEED_AGENT_CODES, SEED_ORG_ID


def test_seed_lists_six_agents(client, headers):
    resp = client.get("/api/v1/agents", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert set(body.keys()) == {"items", "next_cursor"}
    codes = sorted(a["agent_code"] for a in body["items"])
    assert codes == SEED_AGENT_CODES


def test_seed_agents_have_names_departments_and_idle_status(client, headers):
    resp = client.get("/api/v1/agents", headers=headers)
    by_code = {a["agent_code"]: a for a in resp.json()["items"]}
    assert by_code["AGT-001"]["name"] == "Muse Admin"
    assert by_code["AGT-001"]["department"] == "Management"
    assert by_code["AGT-002"]["name"] == "Muse Coder"
    assert by_code["AGT-003"]["name"] == "Muse n8n"
    assert by_code["AGT-004"]["name"] == "Muse DB"
    assert by_code["AGT-005"]["name"] == "Muse Infra"
    assert by_code["AGT-006"]["name"] == "Muse QA"
    for agent in by_code.values():
        assert agent["operational_status"] == "IDLE"
        assert agent["capabilities"], agent["agent_code"]
        assert agent["permissions"], agent["agent_code"]
        assert agent["last_seen_at"] is None
        # Mock agents: no session, no secret, nothing to leak.
        assert "provider_session" not in agent
        assert "token" not in agent and "secret" not in agent


def test_get_agent_by_code_and_by_id(client, headers):
    by_code = client.get("/api/v1/agents/AGT-002", headers=headers)
    assert by_code.status_code == 200
    assert by_code.json()["name"] == "Muse Coder"
    agent_id = by_code.json()["id"]
    by_id = client.get(f"/api/v1/agents/{agent_id}", headers=headers)
    assert by_id.status_code == 200
    assert by_id.json()["agent_code"] == "AGT-002"


def test_agent_status_endpoint(client, headers):
    resp = client.get("/api/v1/agents/AGT-006/status", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["operational_status"] == "IDLE"
    assert resp.json()["last_seen_at"] is None


def test_list_agents_filters(client, headers):
    resp = client.get("/api/v1/agents?department=Engineering", headers=headers)
    assert [a["agent_code"] for a in resp.json()["items"]] == ["AGT-002"]
    resp = client.get("/api/v1/agents?status=BUSY", headers=headers)
    assert resp.json()["items"] == []
