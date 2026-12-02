"""Helpers for Phase 2 task-flow tests (mock agents only)."""

ORCH = {"X-Actor-Role": "orchestrator"}


def agent_headers(code: str) -> dict:
    return {"X-Actor-Agent": code}


def make_project(client, headers, name="Pilot"):
    resp = client.post("/api/v1/projects", json={"name": name},
                       headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def make_task(client, headers, project_id, **overrides):
    body = {"project_id": project_id, "title": "Build API endpoint"}
    body.update(overrides)
    resp = client.post("/api/v1/tasks", json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def assign(client, headers, task_id, agent_id=None):
    body = {}
    if agent_id:
        body["agent_id"] = agent_id
    resp = client.post(f"/api/v1/tasks/{task_id}/assign", json=body,
                       headers={**headers, **ORCH})
    assert resp.status_code == 200, resp.text
    return resp.json()


def claim(client, headers, task_id, agent_code, version=None):
    body = {}
    if version is not None:
        body["version"] = version
    resp = client.post(f"/api/v1/tasks/{task_id}/claim", json=body,
                       headers={**headers, **agent_headers(agent_code)})
    assert resp.status_code == 200, resp.text
    return resp.json()


def execute(client, headers, task_id, agent_code, provider=None,
            context=None):
    """Phase 3: run the owner agent's provider adapter on a claimed
    task. Returns the parsed AdapterResult (asserts 200)."""
    body = {}
    if provider is not None:
        body["provider"] = provider
    if context is not None:
        body["context"] = context
    resp = client.post(f"/api/v1/tasks/{task_id}/execute", json=body,
                       headers={**headers, **agent_headers(agent_code)})
    assert resp.status_code == 200, resp.text
    return resp.json()


def execute_raw(client, headers, task_id, agent_code, provider=None,
                context=None):
    """Same as execute() but returns the raw response (for error
    assertions)."""
    body = {}
    if provider is not None:
        body["provider"] = provider
    if context is not None:
        body["context"] = context
    return client.post(f"/api/v1/tasks/{task_id}/execute", json=body,
                       headers={**headers, **agent_headers(agent_code)})


def drive_to_claimed(client, headers, project_id, **task_overrides):
    """Create -> assign (auto-pick) -> claim. Returns (task, owner_code)."""
    task = make_task(client, headers, project_id, **task_overrides)
    assigned = assign(client, headers, task["id"])
    owner = client.get(f"/api/v1/agents/{assigned['owner_agent_id']}",
                       headers=headers).json()["agent_code"]
    claimed = claim(client, headers, task["id"], owner)
    assert claimed["status"] == "IN_PROGRESS"
    return claimed, owner


def complete(client, headers, task_id, agent_code):
    resp = client.post(
        f"/api/v1/tasks/{task_id}/complete",
        json={"result_ref": "repo:ai-company@abc123",
              "result_summary": "Endpoint implemented and tested.",
              "evidence": ["tests pass"]},
        headers={**headers, **agent_headers(agent_code)})
    assert resp.status_code == 200, resp.text
    return resp.json()


def review(client, headers, task_id, verdict, notes="ok"):
    resp = client.post(f"/api/v1/tasks/{task_id}/review",
                       json={"verdict": verdict, "notes": notes},
                       headers={**headers, **agent_headers("AGT-006")})
    assert resp.status_code == 200, resp.text
    return resp.json()


def decide(client, headers, approval_id, decision, decided_by="mohamed"):
    return client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        json={"decision": decision, "decided_by": decided_by},
        headers=headers)


def drive_to_qa(client, headers, project_id, **task_overrides):
    """Create -> assign (auto-pick) -> claim -> complete.
    Returns (task, owner_code)."""
    task = make_task(client, headers, project_id, **task_overrides)
    assigned = assign(client, headers, task["id"])
    owner_id = assigned["owner_agent_id"]
    owner = client.get(f"/api/v1/agents/{owner_id}", headers=headers).json()
    claimed = claim(client, headers, task["id"], owner["agent_code"])
    completed = complete(client, headers, task["id"], owner["agent_code"])
    assert completed["status"] == "IN_QA_REVIEW"
    return completed, owner["agent_code"]


def drive_to_done(client, headers, project_id, **task_overrides):
    """Full happy path to DONE. Returns the final task dict."""
    task, _owner = drive_to_qa(client, headers, project_id, **task_overrides)
    reviewed = review(client, headers, task["id"], "APPROVED")
    assert reviewed["status"] == "AWAITING_APPROVAL"
    approval = reviewed["approval"]
    resp = decide(client, headers, approval["id"], "APPROVE")
    assert resp.status_code == 200, resp.text
    final = client.get(f"/api/v1/tasks/{task['id']}", headers=headers).json()
    assert final["status"] == "DONE"
    return final
