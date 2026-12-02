"""Cross-organization access: always 404, never 403 (SPEC-1.0 S5)."""

from tests.conftest import SEED_ORG_ID


def test_cross_org_agent_read_is_404(client, headers, other_org):
    other_headers = {"X-Organization-Id": other_org["id"]}
    # Seed agent belongs to the seed org; the other org must not see it.
    resp = client.get("/api/v1/agents/AGT-002", headers=other_headers)
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "NOT_FOUND"
    # ... and must not see it in a list either.
    codes = [a["agent_code"] for a in
             client.get("/api/v1/agents", headers=other_headers).json()["items"]]
    assert "AGT-002" not in codes


def test_cross_org_organization_read_is_404(client, headers, other_org):
    resp = client.get(f"/api/v1/organizations/{SEED_ORG_ID}",
                      headers={"X-Organization-Id": other_org["id"]})
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "NOT_FOUND"


def test_cross_org_department_and_project_reads_are_404(client, headers, other_org):
    other_headers = {"X-Organization-Id": other_org["id"]}
    dept_id = client.get("/api/v1/departments", headers=headers).json()["items"][0]["id"]
    assert client.get(f"/api/v1/departments/{dept_id}",
                      headers=other_headers).status_code == 404
    project = client.post("/api/v1/projects", json={"name": "Secret"},
                          headers=headers).json()
    assert client.get(f"/api/v1/projects/{project['id']}",
                      headers=other_headers).status_code == 404


def test_cross_org_heartbeat_is_404(client, headers, other_org):
    other_headers = {"X-Organization-Id": other_org["id"]}
    resp = client.post("/api/v1/agents/AGT-001/heartbeat", json={},
                       headers=other_headers)
    assert resp.status_code == 404
