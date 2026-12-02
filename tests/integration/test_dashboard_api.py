"""Phase 6 dashboard: read-only views over GET /api/v1/...

The dashboard itself is static files at /dashboard/ served by the
API app; the views it renders come from the GET endpoints below.
These tests pin the contract the dashboard depends on:
- each read endpoint returns the tenant's own data;
- cross-tenant reads are 404 (existence never leaked);
- the dashboard serves GET/HEAD only — no dashboard endpoint
  writes state (POST/PUT/PATCH/DELETE are 405).
"""

from tests.task_helpers import make_project, make_task

TEN_STATES = (
    "NEW", "READY", "ASSIGNED", "IN_PROGRESS", "BLOCKED",
    "IN_QA_REVIEW", "AWAITING_APPROVAL", "REWORK", "DONE", "CANCELLED",
)


def test_dashboard_serves_static_read_only_pages(client):
    page = client.get("/dashboard/")
    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    assert "Task board" in page.text
    assert "Agent health" in page.text
    assert "Approvals" in page.text
    assert "Activity feed" in page.text
    js = client.get("/dashboard/app.js")
    assert js.status_code == 200
    # The front-end fetches GET only: no write call anywhere.
    # (fetch with an explicit method, or any write verb, fails.)
    assert "fetch(" in js.text
    assert "method:" not in js.text
    for verb in ("POST", "PUT", "PATCH", "DELETE"):
        assert f'"{verb}"' not in js.text and f"'{verb}'" not in js.text


def test_dashboard_endpoints_reject_writes(client):
    # StaticFiles serves GET/HEAD only; anything else is 405, so
    # no dashboard URL can change state.
    for method in ("post", "put", "patch", "delete"):
        resp = getattr(client, method)("/dashboard/")
        assert resp.status_code == 405


def test_dashboard_read_endpoints_return_tenant_data(client, headers):
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"], title="Dashboard probe")
    assert task["status"] == "NEW"

    tasks = client.get("/api/v1/tasks", headers=headers).json()
    assert [t["id"] for t in tasks["items"]] == [task["id"]]
    assert tasks["items"][0]["title"] == "Dashboard probe"

    agents = client.get("/api/v1/agents", headers=headers).json()
    assert len(agents["items"]) == 6
    assert {a["agent_code"] for a in agents["items"]} == {
        "AGT-001", "AGT-002", "AGT-003", "AGT-004", "AGT-005", "AGT-006"}
    assert all(a["operational_status"] in
               ("IDLE", "BUSY", "UNAVAILABLE") for a in agents["items"])
    assert all("last_seen_at" in a for a in agents["items"])

    events = client.get("/api/v1/events/stream", headers=headers).json()
    assert any(e["task_id"] == task["id"] for e in events["items"])

    approvals = client.get("/api/v1/approvals", headers=headers).json()
    assert approvals["items"] == []

    report = client.get("/api/v1/reports/operations", headers=headers).json()
    assert report["tasks_total"] == 1
    assert set(report["by_status"]) == set(TEN_STATES)
    # Created NEW, then the list's readiness refresh moves a
    # dependency-free task to READY.
    assert report["by_status"]["READY"] == 1


def test_dashboard_reads_are_404_cross_tenant(client, headers, other_org):
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"], title="Tenant probe")
    other = {"X-Organization-Id": other_org["id"]}

    # Cross-tenant task read is 404, never 403 (no existence leak).
    assert client.get(f"/api/v1/tasks/{task['id']}",
                      headers=other).status_code == 404
    # Cross-tenant lists are empty, not the seed tenant's data.
    assert client.get("/api/v1/tasks", headers=other).json()["items"] == []
    assert client.get("/api/v1/agents", headers=other).json()["items"] == []
    assert client.get("/api/v1/events/stream",
                      headers=other).json()["items"] == []
    assert client.get("/api/v1/approvals",
                      headers=other).json()["items"] == []
    health = client.get("/api/v1/health/agents", headers=other).json()
    assert health["agents"] == []
    assert health["agents_total"] == 0


def test_health_agents_endpoint_shape_and_heartbeat(client, headers):
    health = client.get("/api/v1/health/agents", headers=headers).json()
    assert health["agents_total"] == 6
    assert health["lease_minutes"] == 15
    assert health["heartbeat_interval_seconds"] == 60
    assert health["heartbeat_stale_after_seconds"] == 120
    assert health["stale_lease_count"] == 0
    assert health["stale_leases"] == []
    codes = [a["agent_code"] for a in health["agents"]]
    assert codes == sorted(codes) == [
        "AGT-001", "AGT-002", "AGT-003", "AGT-004", "AGT-005", "AGT-006"]
    # Seeded agents never heartbeated: all stale at first read.
    assert health["stale_agents"] == 6
    assert all(a["heartbeat_stale"] for a in health["agents"])
    assert all(a["last_seen_at"] is None for a in health["agents"])

    # One heartbeat clears staleness for that agent only.
    agent = client.get("/api/v1/agents/AGT-002", headers=headers).json()
    beat = client.post(f"/api/v1/agents/{agent['id']}/heartbeat",
                       json={}, headers=headers)
    assert beat.status_code == 200
    health = client.get("/api/v1/health/agents", headers=headers).json()
    assert health["stale_agents"] == 5
    fresh = [a for a in health["agents"] if a["agent_code"] == "AGT-002"][0]
    assert fresh["heartbeat_stale"] is False
    assert fresh["last_seen_at"] is not None
