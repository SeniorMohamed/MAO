"""State machine: legal/illegal transitions, versioning, cancellation."""

from tests.conftest import SEED_ORG_ID
from tests.task_helpers import (ORCH, agent_headers, assign, claim, complete,
                                decide, drive_to_qa, make_project, make_task,
                                review)


def test_create_task_is_new_and_patch_never_changes_status(client, headers):
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"])
    assert task["status"] == "NEW"
    assert task["version"] == 1
    # PATCH with a status field is ignored: status is never written by PATCH.
    patched = client.patch(f"/api/v1/tasks/{task['id']}",
                           json={"title": "Renamed", "status": "DONE"},
                           headers=headers)
    assert patched.status_code == 200
    assert patched.json()["title"] == "Renamed"
    assert patched.json()["status"] == "NEW"


def test_version_conflict_on_patch(client, headers):
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"])
    resp = client.patch(f"/api/v1/tasks/{task['id']}",
                        json={"title": "x", "version": 99}, headers=headers)
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "VERSION_CONFLICT"


def test_illegal_transitions_are_rejected(client, headers):
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"])
    tid = task["id"]
    # Claim before assignment: not claimable.
    resp = client.post(f"/api/v1/tasks/{tid}/claim", json={},
                       headers={**headers, **agent_headers("AGT-002")})
    assert resp.status_code == 409
    # Complete from NEW: illegal.
    resp = client.post(
        f"/api/v1/tasks/{tid}/complete",
        json={"result_ref": "x", "result_summary": "y"},
        headers={**headers, **agent_headers("AGT-002")})
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "INVALID_STATE_TRANSITION"
    # Review from NEW: illegal.
    resp = client.post(f"/api/v1/tasks/{tid}/review",
                       json={"verdict": "APPROVED"},
                       headers={**headers, **agent_headers("AGT-006")})
    assert resp.status_code == 400
    # No jump NEW -> DONE through an event either.
    resp = client.post(f"/api/v1/tasks/{tid}/events",
                       json={"event_type": "TASK_PROGRESS", "payload": {}},
                       headers={**headers, **agent_headers("AGT-002")})
    assert resp.status_code == 400


def test_assign_requires_orchestrator(client, headers):
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"])
    resp = client.post(f"/api/v1/tasks/{task['id']}/assign", json={},
                       headers={**headers, **agent_headers("AGT-002")})
    assert resp.status_code == 403
    resp = client.post(f"/api/v1/tasks/{task['id']}/assign", json={},
                       headers=headers)
    assert resp.status_code == 403


def test_cancel_only_by_mohamed_and_terminal_after(client, headers):
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"])
    tid = task["id"]
    resp = client.post(
        f"/api/v1/tasks/{tid}/events",
        json={"event_type": "TASK_CANCELLED",
              "payload": {"decided_by": "hermes", "reason": "no"}},
        headers=headers)
    assert resp.status_code == 403
    resp = client.post(
        f"/api/v1/tasks/{tid}/events",
        json={"event_type": "TASK_CANCELLED",
              "payload": {"decided_by": "mohamed", "reason": "scope cut"}},
        headers=headers)
    assert resp.status_code == 200
    assert resp.json()["status"] == "CANCELLED"
    # Terminal: nothing may move it again.
    resp = client.post(f"/api/v1/tasks/{tid}/assign", json={},
                       headers={**headers, **ORCH})
    assert resp.status_code == 422


def test_block_and_unblock_round_trip(client, headers):
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"],
                     required_capabilities=["code_generation"])
    assigned = assign(client, headers, task["id"])
    owner = client.get(f"/api/v1/agents/{assigned['owner_agent_id']}",
                       headers=headers).json()["agent_code"]
    claimed = claim(client, headers, task["id"], owner)
    assert claimed["status"] == "IN_PROGRESS"
    blocked = client.post(
        f"/api/v1/tasks/{task['id']}/events",
        json={"event_type": "TASK_BLOCKED",
              "payload": {"blocker_type": "waiting_info",
                          "reason": "Need the API key."}},
        headers={**headers, **agent_headers(owner)})
    assert blocked.status_code == 200
    assert blocked.json()["status"] == "BLOCKED"
    unblocked = client.post(
        f"/api/v1/tasks/{task['id']}/events",
        json={"event_type": "TASK_UNBLOCKED", "payload": {}},
        headers={**headers, **agent_headers(owner)})
    assert unblocked.status_code == 200
    assert unblocked.json()["status"] == "ASSIGNED"


def test_every_transition_is_logged(client, headers):
    project = make_project(client, headers)
    task, _owner = drive_to_qa(client, headers, project["id"],
                               required_capabilities=["code_generation"])
    events = client.get(f"/api/v1/tasks/{task['id']}/events",
                        headers=headers).json()["items"]
    types = [e["event_type"] for e in events]
    for expected in ("TASK_CREATED", "TASK_READY", "TASK_ASSIGNED",
                     "TASK_CLAIMED", "TASK_COMPLETED"):
        assert expected in types, types
    claimed = [e for e in events if e["event_type"] == "TASK_CLAIMED"][0]
    assert claimed["from_status"] == "ASSIGNED"
    assert claimed["to_status"] == "IN_PROGRESS"
