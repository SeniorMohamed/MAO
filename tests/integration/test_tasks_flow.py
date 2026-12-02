"""End-to-end Phase 2 flows: happy path, QA rework loop, queue, idempotency."""

from tests.task_helpers import (ORCH, agent_headers, assign, claim, complete,
                                decide, drive_to_done, drive_to_qa,
                                make_project, make_task, review)


def test_full_happy_path_to_done(client, headers):
    project = make_project(client, headers)
    final = drive_to_done(client, headers, project["id"],
                          required_capabilities=["code_generation"])
    assert final["status"] == "DONE"
    assert final["owner_agent_id"] is not None
    events = client.get(f"/api/v1/tasks/{final['id']}/events",
                        headers=headers).json()["items"]
    assert [e["event_type"] for e in events] == [
        "TASK_CREATED", "TASK_READY", "TASK_ASSIGNED", "TASK_CLAIMED",
        "TASK_COMPLETED", "TASK_REVIEW", "TASK_DONE", "APPROVAL_GRANTED"]
    report = client.get("/api/v1/reports/operations",
                        headers=headers).json()
    assert report["by_status"]["DONE"] == 1
    assert report["tasks_total"] == 1
    assert report["pending_approvals"] == 0


def test_qa_rework_loop_then_done(client, headers):
    project = make_project(client, headers)
    task, owner = drive_to_qa(client, headers, project["id"],
                              required_capabilities=["code_generation"])
    reviewed = review(client, headers, task["id"], "REWORK",
                      notes="Tests missing for edge cases.")
    assert reviewed["status"] == "REWORK"
    # QA cannot modify the output or close the task; only the owner resumes.
    resumed = client.post(
        f"/api/v1/tasks/{task['id']}/events",
        json={"event_type": "TASK_RESUMED", "payload": {}},
        headers={**headers, **agent_headers(owner)})
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "IN_PROGRESS"
    complete(client, headers, task["id"], owner)
    reviewed = review(client, headers, task["id"], "APPROVED")
    resp = decide(client, headers, reviewed["approval"]["id"], "REJECT")
    assert resp.status_code == 200
    assert client.get(f"/api/v1/tasks/{task['id']}",
                      headers=headers).json()["status"] == "REWORK"
    # Second round: resume, submit, approve, Mohamed approves.
    resumed = client.post(
        f"/api/v1/tasks/{task['id']}/events",
        json={"event_type": "TASK_RESUMED", "payload": {}},
        headers={**headers, **agent_headers(owner)})
    assert resumed.json()["status"] == "IN_PROGRESS"
    complete(client, headers, task["id"], owner)
    reviewed = review(client, headers, task["id"], "APPROVED")
    resp = decide(client, headers, reviewed["approval"]["id"], "APPROVE")
    assert resp.status_code == 200
    assert client.get(f"/api/v1/tasks/{task['id']}",
                      headers=headers).json()["status"] == "DONE"


def test_queue_orders_by_priority_then_age(client, headers):
    project = make_project(client, headers)
    low = make_task(client, headers, project["id"], title="low", priority=3)
    high = make_task(client, headers, project["id"], title="high", priority=1)
    mid = make_task(client, headers, project["id"], title="mid", priority=2)
    queue = client.get("/api/v1/tasks/queue", headers=headers).json()["items"]
    titles = [t["title"] for t in queue]
    assert titles.index("high") < titles.index("mid") < titles.index("low")
    assert all(t["status"] == "READY" for t in queue)
    assert low["id"] in [t["id"] for t in queue]


def test_create_idempotency(client, headers):
    project = make_project(client, headers)
    body = {"project_id": project["id"], "title": "Same task"}
    key = {"Idempotency-Key": "task-001"}
    first = client.post("/api/v1/tasks", json=body,
                        headers={**headers, **key})
    assert first.status_code == 201
    again = client.post("/api/v1/tasks", json=body,
                        headers={**headers, **key})
    assert again.status_code == 201
    assert again.json()["id"] == first.json()["id"]
    listed = client.get("/api/v1/tasks", headers=headers).json()["items"]
    assert len([t for t in listed if t["title"] == "Same task"]) == 1
    different = client.post(
        "/api/v1/tasks", json={"project_id": project["id"], "title": "Other"},
        headers={**headers, **key})
    assert different.status_code == 409
    assert different.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


def test_progress_heartbeat_and_event_stream(client, headers):
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"],
                     required_capabilities=["code_generation"])
    assigned = assign(client, headers, task["id"])
    owner = client.get(f"/api/v1/agents/{assigned['owner_agent_id']}",
                       headers=headers).json()["agent_code"]
    claim(client, headers, task["id"], owner)
    hb = client.post(f"/api/v1/tasks/{task['id']}/heartbeat",
                     json={"note": "halfway"},
                     headers={**headers, **agent_headers(owner)})
    assert hb.status_code == 200
    assert hb.json()["lease_until"] is not None
    progress = client.post(
        f"/api/v1/tasks/{task['id']}/events",
        json={"event_type": "TASK_PROGRESS",
              "payload": {"summary": "50% done", "percent": 50}},
        headers={**headers, **agent_headers(owner)})
    assert progress.status_code == 200
    assert progress.json()["event_type"] == "TASK_PROGRESS"
    stream = client.get("/api/v1/events/stream", headers=headers).json()["items"]
    assert any(e["event_type"] == "TASK_HEARTBEAT" for e in stream)
    assert any(e["event_type"] == "TASK_PROGRESS" for e in stream)
