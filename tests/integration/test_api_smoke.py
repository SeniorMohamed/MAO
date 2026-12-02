"""API smoke: health, organizations, departments, projects."""

from tests.conftest import SEED_ORG_ID


def test_health_endpoints(client):
    for path in ("/health", "/api/v1/health"):
        resp = client.get(path)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["spec"] == "SPEC-1.0"


def test_organizations_crud(client, headers):
    created = client.post("/api/v1/organizations",
                          json={"name": "Acme Corp", "slug": "acme-corp"},
                          headers=headers)
    assert created.status_code == 201
    org_id = created.json()["id"]
    # List for the seed tenant returns only the seed org (tenant-scoped).
    listed = client.get("/api/v1/organizations", headers=headers).json()
    assert [o["slug"] for o in listed["items"]] == ["ai-company"]
    # The new org is visible only under its own tenant header.
    own = client.get(f"/api/v1/organizations/{org_id}",
                     headers={"X-Organization-Id": org_id})
    assert own.status_code == 200
    assert own.json()["slug"] == "acme-corp"
    # Duplicate slug is a conflict.
    dup = client.post("/api/v1/organizations",
                      json={"name": "Acme 2", "slug": "acme-corp"}, headers=headers)
    assert dup.status_code == 409


def test_departments_crud(client, headers):
    created = client.post("/api/v1/departments",
                          json={"name": "Research", "description": "R&D"},
                          headers=headers)
    assert created.status_code == 201
    dept_id = created.json()["id"]
    fetched = client.get(f"/api/v1/departments/{dept_id}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Research"
    names = [d["name"] for d in client.get("/api/v1/departments", headers=headers).json()["items"]]
    assert "Management" in names and "Research" in names
    # Duplicate department name in the same org is a conflict.
    dup = client.post("/api/v1/departments", json={"name": "Research"}, headers=headers)
    assert dup.status_code == 409


def test_projects_registry_only(client, headers):
    created = client.post("/api/v1/projects",
                          json={"name": "Pilot", "description": "First pilot",
                                "priority": 2}, headers=headers)
    assert created.status_code == 201
    assert created.json()["status"] == "PLANNING"
    listed = client.get("/api/v1/projects", headers=headers).json()
    assert [p["name"] for p in listed["items"]] == ["Pilot"]


def test_task_endpoints_exist_in_phase2(client, headers):
    # Task Engine is Phase 2 — the task routes exist now.
    assert client.get("/api/v1/tasks", headers=headers).status_code == 200
    assert client.get("/api/v1/tasks/queue", headers=headers).status_code == 200
    assert client.get("/api/v1/approvals", headers=headers).status_code == 200
    assert client.get("/api/v1/events/stream", headers=headers).status_code == 200
    assert client.get("/api/v1/reports/operations", headers=headers).status_code == 200
