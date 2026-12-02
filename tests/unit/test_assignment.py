"""Assignment Engine: scoring, eligibility, atomic claim, release."""

from tests.task_helpers import (ORCH, agent_headers, assign, claim,
                                make_project, make_task)


def test_best_agent_wins_by_skill(client, headers):
    project = make_project(client, headers)
    coder_task = make_task(client, headers, project["id"],
                           required_capabilities=["code_generation"])
    assigned = assign(client, headers, coder_task["id"])
    assert assigned["assignment"]["agent_code"] == "AGT-002"
    assert assigned["assignment"]["score"] > 0
    assert "skill" in assigned["assignment"]["reason"]
    db_task = make_task(client, headers, project["id"],
                        required_capabilities=["schema_design"])
    assert assign(client, headers, db_task["id"])["assignment"]["agent_code"] == "AGT-004"


def test_admin_and_qa_never_execute(client, headers):
    project = make_project(client, headers)
    # Only Admin has "planning" — no eligible executor exists.
    task = make_task(client, headers, project["id"],
                     required_capabilities=["planning"])
    resp = client.post(f"/api/v1/tasks/{task['id']}/assign", json={},
                       headers={**headers, **ORCH})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "TASK_NOT_ASSIGNABLE"
    # Only QA has "acceptance_testing".
    qa_task = make_task(client, headers, project["id"],
                        required_capabilities=["acceptance_testing"])
    resp = client.post(f"/api/v1/tasks/{qa_task['id']}/assign", json={},
                       headers={**headers, **ORCH})
    assert resp.status_code == 422


def test_named_agent_must_be_eligible(client, headers):
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"],
                     required_capabilities=["code_generation"])
    coder = client.get("/api/v1/agents/AGT-002", headers=headers).json()
    db = client.get("/api/v1/agents/AGT-004", headers=headers).json()
    resp = client.post(f"/api/v1/tasks/{task['id']}/assign",
                       json={"agent_id": db["id"]},
                       headers={**headers, **ORCH})
    assert resp.status_code == 422
    ok = client.post(f"/api/v1/tasks/{task['id']}/assign",
                     json={"agent_id": coder["id"]},
                     headers={**headers, **ORCH})
    assert ok.status_code == 200
    assert ok.json()["owner_agent_id"] == coder["id"]


def test_claim_is_atomic_and_owner_only(client, headers):
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"],
                     required_capabilities=["code_generation"])
    assigned = assign(client, headers, task["id"])
    owner = client.get(f"/api/v1/agents/{assigned['owner_agent_id']}",
                       headers=headers).json()["agent_code"]
    assert owner == "AGT-002"
    # Another agent may not claim it.
    resp = client.post(f"/api/v1/tasks/{task['id']}/claim", json={},
                       headers={**headers, **agent_headers("AGT-003")})
    assert resp.status_code == 403
    # Owner claims once; a second claim (by anyone) is 409.
    claim(client, headers, task["id"], owner)
    resp = client.post(f"/api/v1/tasks/{task['id']}/claim", json={},
                       headers={**headers, **agent_headers(owner)})
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "ALREADY_CLAIMED"


def test_release_returns_task_to_ready(client, headers):
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"],
                     required_capabilities=["code_generation"])
    assigned = assign(client, headers, task["id"])
    assert assigned["status"] == "ASSIGNED"
    released = client.post(f"/api/v1/tasks/{task['id']}/release", json={},
                           headers={**headers, **ORCH})
    assert released.status_code == 200
    assert released.json()["status"] == "READY"
    assert released.json()["owner_agent_id"] is None
    # It can be assigned again.
    assert assign(client, headers, task["id"])["status"] == "ASSIGNED"
