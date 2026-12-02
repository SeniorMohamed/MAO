"""Phase 7: runbook smoke — the verify sequence in docs/RUNBOOK.md §4,
run against the local API (TestClient, in-memory store).

Steps, in order: /health (liveness) -> /api/v1/health/ready
(readiness) -> agents list (6 seeded agents) -> agent health ->
one READY task claimed by its mock owner (create project, create
task, assign, claim -> IN_PROGRESS with a lease).
"""

from tests.conftest import SEED_ORG_ID
from tests.task_helpers import claim, drive_to_claimed, make_project, make_task


def test_runbook_verify_liveness_and_readiness(client):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["version"] == "0.7.0-phase7"

    ready = client.get("/api/v1/health/ready")
    assert ready.status_code == 200, ready.text
    assert ready.json()["status"] == "ready"
    assert ready.json()["store_reachable"] is True


def test_runbook_verify_agents_list(client, headers):
    resp = client.get("/api/v1/agents", headers=headers)
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    codes = sorted(a["agent_code"] for a in items)
    assert codes == ["AGT-001", "AGT-002", "AGT-003",
                     "AGT-004", "AGT-005", "AGT-006"]


def test_runbook_verify_agent_health_endpoint(client, headers):
    resp = client.get("/api/v1/health/agents", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["agents_total"] == 6
    assert body["lease_minutes"] == 15
    assert body["heartbeat_interval_seconds"] == 60
    assert body["heartbeat_stale_after_seconds"] == 120
    assert body["stale_lease_count"] == 0


def test_runbook_verify_task_claim_flow(client, headers):
    project = make_project(client, headers, name="Runbook Smoke")
    claimed, owner = drive_to_claimed(client, headers, project["id"])
    assert claimed["status"] == "IN_PROGRESS"
    assert claimed["owner_agent_id"]
    assert claimed["lease_until"], "claimed task must hold a 15-min lease"
    # The owner is BUSY while the task runs.
    agent = client.get(f"/api/v1/agents/{claimed['owner_agent_id']}",
                       headers=headers).json()
    assert agent["operational_status"] == "BUSY"
    assert agent["agent_code"] == owner
