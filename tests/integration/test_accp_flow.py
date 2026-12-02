"""Integration: ACCP/1.0 end-to-end flow (Phase 4, SPEC-1.0 S2).

ASSIGN -> ACK -> PROGRESS -> COMPLETED over ACCP messages only;
no-ACK releases the assignment; a replayed message has no
duplicate effect; a missed heartbeat past the lease BLOCKs the
task and raises a SYSTEM_ALERT to the Orchestrator.
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from tests.task_helpers import make_project, make_task

ORCH = {"X-Actor-Role": "orchestrator"}
PAST = "2020-01-01T00:00:00Z"


def _msg(msg_id, key, sender, recipient, msg_type, task_id, payload,
         correlation="PRJ-pilot"):
    raw = {
        "protocol": "ACCP/1.0",
        "message_id": msg_id,
        "correlation_id": correlation,
        "idempotency_key": key,
        "from": sender,
        "to": recipient,
        "type": msg_type,
        "payload": payload,
        "created_at": "2026-12-02T00:00:00Z",
    }
    if task_id is not None:
        raw["task_id"] = task_id
    return raw


def _send(client, headers, raw, actor_headers):
    return client.post("/api/v1/accp/messages", json=raw,
                       headers={**headers, **actor_headers})


@pytest.fixture()
def app_client():
    app = create_app()
    return app, TestClient(app)


@pytest.fixture()
def flow(app_client, headers):
    """A READY task + the store, for direct lease manipulation."""
    app, client = app_client
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"])
    return app, client, task


def _assign_via_accp(client, headers, task_id, agent="AGT-002"):
    raw = _msg(f"MSG-{uuid.uuid4()}", f"assign-{task_id}", "ORCHESTRATOR",
               agent, "TASK_ASSIGN", task_id,
               {"instructions": "Build the endpoint.",
                "acceptance_criteria": ["tests pass"], "priority": 3})
    resp = _send(client, headers, raw, ORCH)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _ack_via_api(client, headers, message_id, agent="AGT-002",
                 accepted=True):
    return client.post(f"/api/v1/accp/messages/{message_id}/ack",
                       json={"accepted": accepted},
                       headers={**headers, "X-Actor-Agent": agent})


def _task(client, headers, task_id):
    resp = client.get(f"/api/v1/tasks/{task_id}", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _events(client, headers, task_id):
    resp = client.get(f"/api/v1/tasks/{task_id}/events", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()["items"]


def test_assign_ack_progress_completed_end_to_end(flow, headers):
    app, client, task = flow
    task_id = task["id"]

    # ASSIGN: Orchestrator -> AGT-002. The delivered message carries
    # the authoritative lease_until from the Task Engine.
    assigned = _assign_via_accp(client, headers, task_id)
    assert assigned["type"] == "TASK_ASSIGN"
    assert assigned["payload"]["lease_until"]
    assert assigned["status"] == "DELIVERED"
    assert _task(client, headers, task_id)["status"] == "ASSIGNED"

    # The agent sees the assignment in its own inbox.
    inbox = client.get("/api/v1/accp/messages",
                       params={"task_id": task_id},
                       headers={**headers, "X-Actor-Agent": "AGT-002"})
    assert inbox.status_code == 200
    assert [m["message_id"] for m in inbox.json()["items"]] == [
        assigned["message_id"]]

    # ACK: the named owner accepts -> claim -> IN_PROGRESS.
    ack = _ack_via_api(client, headers, assigned["message_id"])
    assert ack.status_code == 200, ack.text
    assert ack.json()["type"] == "TASK_ACK"
    assert _task(client, headers, task_id)["status"] == "IN_PROGRESS"

    # PROGRESS: renews the lease, stays IN_PROGRESS.
    progress = _msg(f"MSG-{uuid.uuid4()}", f"progress-{task_id}",
                    "AGT-002", "ORCHESTRATOR", "TASK_PROGRESS", task_id,
                    {"summary": "Half done.", "last_action": "wrote tests",
                     "percent": 50})
    resp = _send(client, headers, progress, {"X-Actor-Agent": "AGT-002"})
    assert resp.status_code == 201, resp.text
    assert _task(client, headers, task_id)["status"] == "IN_PROGRESS"

    # COMPLETED: result goes to QA review (IN_QA_REVIEW), never
    # straight to DONE — ACCP carries the message, the Task Engine
    # owns the state.
    done = _msg(f"MSG-{uuid.uuid4()}", f"done-{task_id}",
                "AGT-002", "ORCHESTRATOR", "TASK_COMPLETED", task_id,
                {"artifact_refs": ["art-1"], "result_summary": "Built it.",
                 "evidence": ["tests pass"]})
    resp = _send(client, headers, done, {"X-Actor-Agent": "AGT-002"})
    assert resp.status_code == 201, resp.text
    assert _task(client, headers, task_id)["status"] == "IN_QA_REVIEW"

    # Every routed message was persisted as send + delivery events.
    types = [e["event_type"] for e in _events(client, headers, task_id)]
    assert types.count("ACCP_MESSAGE_SENT") == 4
    assert types.count("ACCP_MESSAGE_DELIVERED") == 4
    assert "TASK_ASSIGNED" in types
    assert "TASK_CLAIMED" in types
    assert "TASK_COMPLETED" in types


def test_declined_ack_releases_assignment(flow, headers):
    app, client, task = flow
    assigned = _assign_via_accp(client, headers, task["id"])
    ack = _ack_via_api(client, headers, assigned["message_id"],
                       accepted=False, )
    assert ack.status_code == 200, ack.text
    assert ack.json()["payload"]["accepted"] is False
    assert _task(client, headers, task["id"])["status"] == "READY"


def test_no_ack_releases_assignment_on_sweep(flow, headers):
    app, client, task = flow
    task_id = task["id"]
    _assign_via_accp(client, headers, task_id)
    assert _task(client, headers, task_id)["status"] == "ASSIGNED"
    # Lease (the 15-minute ACK window) expires with no TASK_ACK.
    app.state.store.tasks[task_id]["lease_until"] = PAST
    resp = client.post("/api/v1/accp/sweep", headers={**headers, **ORCH})
    assert resp.status_code == 200, resp.text
    assert resp.json()["ack_released"][0]["task_id"] == task_id
    assert _task(client, headers, task_id)["status"] == "READY"
    # The release is a recorded event + a SYSTEM_ALERT to the
    # Orchestrator; reassignment is Orchestrator-only (the agent
    # cannot claim a READY task).
    types = [e["event_type"] for e in _events(client, headers, task_id)]
    assert "TASK_ACK_TIMEOUT" in types
    inbox = client.get("/api/v1/accp/messages",
                       headers={**headers, **ORCH})
    alerts = [m for m in inbox.json()["items"]
              if m["type"] == "SYSTEM_ALERT"
              and m["payload"]["subject"] == "ack_timeout"]
    assert len(alerts) == 1


def test_replayed_message_has_no_duplicate_effect(flow, headers):
    app, client, task = flow
    task_id = task["id"]
    assigned = _assign_via_accp(client, headers, task_id)
    _ack_via_api(client, headers, assigned["message_id"])
    assert _task(client, headers, task_id)["status"] == "IN_PROGRESS"

    # Same idempotency key + same body, NEW message_id (a resend):
    # same result, no duplicate side effect.
    progress = _msg(f"MSG-{uuid.uuid4()}", f"progress-{task_id}",
                    "AGT-002", "ORCHESTRATOR", "TASK_PROGRESS", task_id,
                    {"summary": "Half done.", "last_action": "wrote tests"})
    first = _send(client, headers, progress, {"X-Actor-Agent": "AGT-002"})
    assert first.status_code == 201, first.text
    resent = dict(progress)
    resent["message_id"] = f"MSG-{uuid.uuid4()}"
    second = _send(client, headers, resent, {"X-Actor-Agent": "AGT-002"})
    assert second.status_code == 200
    assert second.json()["replayed"] is True
    assert second.json()["message_id"] == first.json()["message_id"]
    sent = [e for e in _events(client, headers, task_id)
            if e["event_type"] == "ACCP_MESSAGE_SENT"
            and e["payload"].get("message_id") == first.json()["message_id"]]
    assert len(sent) == 1

    # Same key + DIFFERENT body -> 409, nothing routed.
    changed = dict(progress)
    changed["message_id"] = f"MSG-{uuid.uuid4()}"
    changed["payload"] = {"summary": "Different work.",
                          "last_action": "other"}
    conflict = _send(client, headers, changed, {"X-Actor-Agent": "AGT-002"})
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


def test_heartbeat_miss_past_lease_blocks_and_alerts(flow, headers):
    app, client, task = flow
    task_id = task["id"]
    assigned = _assign_via_accp(client, headers, task_id)
    _ack_via_api(client, headers, assigned["message_id"])
    assert _task(client, headers, task_id)["status"] == "IN_PROGRESS"

    # No heartbeat within the 15-minute lease.
    app.state.store.tasks[task_id]["lease_until"] = PAST
    resp = client.post("/api/v1/accp/sweep", headers={**headers, **ORCH})
    assert resp.status_code == 200, resp.text
    missed = resp.json()["heartbeat_missed"]
    assert len(missed) == 1
    assert missed[0]["task_id"] == task_id
    assert _task(client, headers, task_id)["status"] == "BLOCKED"

    # Owner marked UNAVAILABLE.
    agent = client.get("/api/v1/agents/AGT-002", headers=headers).json()
    assert agent["operational_status"] == "UNAVAILABLE"

    # SYSTEM_ALERT delivered to the Orchestrator.
    inbox = client.get("/api/v1/accp/messages",
                       headers={**headers, **ORCH})
    alerts = [m for m in inbox.json()["items"]
              if m["type"] == "SYSTEM_ALERT"
              and m["payload"]["subject"] == "heartbeat_missed"]
    assert len(alerts) == 1
    assert alerts[0]["payload"]["severity"] == "critical"
    assert alerts[0]["task_id"] == task_id


def test_ack_from_wrong_agent_rejected(flow, headers):
    app, client, task = flow
    assigned = _assign_via_accp(client, headers, task["id"])
    resp = _ack_via_api(client, headers, assigned["message_id"],
                        agent="AGT-003")
    assert resp.status_code == 403
    assert _task(client, headers, task["id"])["status"] == "ASSIGNED"


def test_late_ack_after_lease_expiry_rejected(flow, headers):
    app, client, task = flow
    task_id = task["id"]
    assigned = _assign_via_accp(client, headers, task_id)
    app.state.store.tasks[task_id]["lease_until"] = PAST
    resp = _ack_via_api(client, headers, assigned["message_id"])
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "ACK_TIMEOUT"
    assert _task(client, headers, task_id)["status"] == "READY"
