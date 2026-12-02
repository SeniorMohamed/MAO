"""Integration: Phase 5 policy enforcement at the API (SPEC-1.0 S3).

- A forbidden action is blocked at the API even when the caller
  is the task's own owner.
- Every policy decision — allow AND deny — is an activity_log
  row, readable via GET /api/v1/audit/policy.
- A level 3 task cannot reach DONE without a recorded Mohamed
  approval (and cannot even start execution without one).
- Governance level can be raised, never lowered.
- ACCP approval requests follow the same rules.
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from tests.conftest import SEED_ORG_ID
from tests.task_helpers import (ORCH, agent_headers, assign, claim, complete,
                                decide, drive_to_qa, make_project, make_task,
                                review)
from tests.unit.test_approvals import (_approve_execution,
                                       _assigned_level_task,
                                       _request_approval)


@pytest.fixture()
def app_client():
    app = create_app()
    return app, TestClient(app)


@pytest.fixture()
def api(app_client, headers):
    _app, client = app_client
    return client


def _policy_rows(app, decision=None, action=None):
    rows = [e for e in app.state.store.activity_log
            if e["event_type"]
            in ("POLICY_ALLOW", "POLICY_DENY")]
    if decision is not None:
        rows = [r for r in rows
                if r["payload"].get("decision") == decision]
    if action is not None:
        rows = [r for r in rows
                if r["payload"].get("action") == action]
    return rows


def _accp_msg(msg_id, key, sender, recipient, msg_type, task_id, payload):
    raw = {
        "protocol": "ACCP/1.0",
        "message_id": msg_id,
        "correlation_id": "PRJ-pilot",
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


def test_forbidden_action_blocked_even_for_task_owner(app_client, headers):
    app, client = app_client
    project = make_project(client, headers)
    task, owner = drive_to_qa(client, headers, project["id"],
                              required_capabilities=["code_generation"])
    # The owner may submit its own work — but it may NOT review it:
    # review belongs to QA only, even for the correct agent.
    resp = client.post(f"/api/v1/tasks/{task['id']}/review",
                       json={"verdict": "APPROVED"},
                       headers={**headers, **agent_headers(owner)})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "POLICY_DENIED"
    assert client.get(f"/api/v1/tasks/{task['id']}",
                      headers=headers).json()["status"] == "IN_QA_REVIEW"
    # The denial is an audit row, with actor + action + reason.
    denies = _policy_rows(app, decision="deny", action="review_task")
    assert len(denies) == 1
    assert denies[0]["payload"]["actor"] == owner
    assert denies[0]["payload"]["reason"]
    assert denies[0]["task_id"] == task["id"]


def test_admin_and_qa_cannot_claim_or_execute(app_client, headers):
    app, client = app_client
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"],
                     required_capabilities=["code_generation"])
    assign(client, headers, task["id"])
    for impostor in ("AGT-001", "AGT-006"):
        resp = client.post(f"/api/v1/tasks/{task['id']}/claim", json={},
                           headers={**headers,
                                    **agent_headers(impostor)})
        assert resp.status_code == 403, impostor
        assert resp.json()["error"]["code"] == "POLICY_DENIED"
    assert client.get(f"/api/v1/tasks/{task['id']}",
                      headers=headers).json()["status"] == "ASSIGNED"
    assert len(_policy_rows(app, decision="deny",
                            action="claim_task")) == 2


def test_audit_rows_exist_for_every_allow_and_deny(app_client, headers):
    app, client = app_client
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"],
                     required_capabilities=["code_generation"])
    assigned = assign(client, headers, task["id"])
    owner = client.get(f"/api/v1/agents/{assigned['owner_agent_id']}",
                       headers=headers).json()["agent_code"]
    claim(client, headers, task["id"], owner)
    # One denied review by the owner.
    client.post(f"/api/v1/tasks/{task['id']}/review",
                json={"verdict": "APPROVED"},
                headers={**headers, **agent_headers(owner)})
    allows = _policy_rows(app, decision="allow")
    denies = _policy_rows(app, decision="deny")
    assert any(r["payload"]["action"] == "create_task" for r in allows)
    assert any(r["payload"]["action"] == "assign_task" for r in allows)
    assert any(r["payload"]["action"] == "claim_task" for r in allows)
    assert any(r["payload"]["action"] == "review_task" for r in denies)
    # And the same rows are readable through the audit API.
    resp = client.get("/api/v1/audit/policy", headers=headers)
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) == len(allows) + len(denies)
    resp = client.get("/api/v1/audit/policy", params={"decision": "deny"},
                      headers=headers)
    assert all(i["payload"]["decision"] == "deny"
               for i in resp.json()["items"])
    assert len(resp.json()["items"]) == len(denies)
    resp = client.get("/api/v1/audit/policy",
                      params={"task_id": task["id"], "action": "claim_task"},
                      headers=headers)
    assert len(resp.json()["items"]) == 1
    assert resp.json()["items"][0]["payload"]["decision"] == "allow"
    # State history stays state history: no POLICY rows in it.
    events = client.get(f"/api/v1/tasks/{task['id']}/events",
                        headers=headers).json()["items"]
    assert all(e["event_type"] not in ("POLICY_ALLOW", "POLICY_DENY")
               for e in events)


def test_level3_cannot_start_or_finish_without_mohamed(app_client, headers):
    app, client = app_client
    project = make_project(client, headers)
    task, owner = _assigned_level_task(client, headers, project["id"], 3)
    # No execution approval at all: cannot even start.
    resp = client.post(f"/api/v1/tasks/{task['id']}/claim", json={},
                       headers={**headers, **agent_headers(owner)})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "APPROVAL_REQUIRED"
    # An approval without a QA verdict is not enough at level 3.
    approval = _approve_execution(client, headers, task["id"], level=3)
    resp = client.post(f"/api/v1/tasks/{task['id']}/claim",
                       json={"approval_id": approval["id"]},
                       headers={**headers, **agent_headers(owner)})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "APPROVAL_QA_REQUIRED"
    # Mohamed approval WITH a QA verdict: execution starts.
    approval = _approve_execution(client, headers, task["id"], level=3,
                                  qa_verdict="APPROVED")
    resp = client.post(f"/api/v1/tasks/{task['id']}/claim",
                       json={"approval_id": approval["id"]},
                       headers={**headers, **agent_headers(owner)})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "IN_PROGRESS"
    assert client.get(f"/api/v1/approvals/{approval['id']}",
                      headers=headers).json()["status"] == "CONSUMED"


def test_level3_full_path_to_done_needs_mohamed_decision(app_client, headers):
    app, client = app_client
    project = make_project(client, headers)
    task, owner = _assigned_level_task(client, headers, project["id"], 3)
    approval = _approve_execution(client, headers, task["id"], level=3,
                                  qa_verdict="APPROVED")
    resp = client.post(f"/api/v1/tasks/{task['id']}/claim",
                       json={"approval_id": approval["id"]},
                       headers={**headers, **agent_headers(owner)})
    assert resp.status_code == 200, resp.text
    complete(client, headers, task["id"], owner)
    reviewed = review(client, headers, task["id"], "APPROVED")
    assert reviewed["status"] == "AWAITING_APPROVAL"
    # Still not DONE: the close needs Mohamed's recorded decision.
    assert client.get(f"/api/v1/tasks/{task['id']}",
                      headers=headers).json()["status"] == "AWAITING_APPROVAL"
    approval = reviewed["approval"]
    resp = decide(client, headers, approval["id"], "APPROVE",
                  decided_by="hermes")
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "APPROVER_NOT_AUTHORIZED"
    assert client.get(f"/api/v1/tasks/{task['id']}",
                      headers=headers).json()["status"] == "AWAITING_APPROVAL"
    resp = decide(client, headers, approval["id"], "APPROVE")
    assert resp.status_code == 200
    assert client.get(f"/api/v1/tasks/{task['id']}",
                      headers=headers).json()["status"] == "DONE"
    # The hermes refusal is in the audit trail.
    denies = [r for r in _policy_rows(app, decision="deny")
              if r["payload"].get("action") == "decide_approval"]
    assert len(denies) == 1
    assert denies[0]["payload"]["actor"] == "HUMAN:hermes"


def test_resume_after_rework_needs_fresh_approval(app_client, headers):
    app, client = app_client
    project = make_project(client, headers)
    task, owner = _assigned_level_task(client, headers, project["id"], 2)
    approval = _approve_execution(client, headers, task["id"], level=2)
    resp = client.post(f"/api/v1/tasks/{task['id']}/claim",
                       json={"approval_id": approval["id"]},
                       headers={**headers, **agent_headers(owner)})
    assert resp.status_code == 200, resp.text
    complete(client, headers, task["id"], owner)
    reviewed = review(client, headers, task["id"], "REWORK")
    assert reviewed["status"] == "REWORK"
    # The spent approval cannot restart the work.
    resp = client.post(f"/api/v1/tasks/{task['id']}/events",
                       json={"event_type": "TASK_RESUMED",
                             "payload": {"approval_id": approval["id"]}},
                       headers={**headers, **agent_headers(owner)})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "APPROVAL_ALREADY_USED"
    # No approval at all is refused too.
    resp = client.post(f"/api/v1/tasks/{task['id']}/events",
                       json={"event_type": "TASK_RESUMED", "payload": {}},
                       headers={**headers, **agent_headers(owner)})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "APPROVAL_REQUIRED"
    # A fresh Mohamed approval restarts the run — and is spent.
    fresh = _approve_execution(client, headers, task["id"], level=2)
    resp = client.post(f"/api/v1/tasks/{task['id']}/events",
                       json={"event_type": "TASK_RESUMED",
                             "payload": {"approval_id": fresh["id"]}},
                       headers={**headers, **agent_headers(owner)})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "IN_PROGRESS"
    assert client.get(f"/api/v1/approvals/{fresh['id']}",
                      headers=headers).json()["status"] == "CONSUMED"


def test_governance_level_raised_never_lowered(app_client, headers):
    app, client = app_client
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"])
    assert task["governance_level"] == 1
    # Raising is allowed (Orchestrator, with an event).
    resp = client.patch(f"/api/v1/tasks/{task['id']}",
                        json={"governance_level": 3},
                        headers={**headers, **ORCH})
    assert resp.status_code == 200, resp.text
    assert resp.json()["governance_level"] == 3
    # Lowering is refused, by anyone, with an audit row.
    resp = client.patch(f"/api/v1/tasks/{task['id']}",
                        json={"governance_level": 1},
                        headers={**headers, **ORCH})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "POLICY_DENIED"
    assert client.get(f"/api/v1/tasks/{task['id']}",
                      headers=headers).json()["governance_level"] == 3
    assert _policy_rows(app, decision="deny", action="patch_task")
    # An agent may not patch at all.
    resp = client.patch(f"/api/v1/tasks/{task['id']}",
                        json={"title": "renamed"},
                        headers={**headers, **agent_headers("AGT-002")})
    assert resp.status_code == 403


def test_accp_approval_request_rules(app_client, headers):
    app, client = app_client
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"], governance_level=2)
    task_id = task["id"]

    def send(sender, msg_type, payload, actor_headers):
        raw = _accp_msg(f"MSG-{uuid.uuid4()}", f"k-{uuid.uuid4()}",
                        sender, "ORCHESTRATOR", msg_type, task_id, payload)
        return client.post("/api/v1/accp/messages", json=raw,
                           headers={**headers, **actor_headers})

    # A coder may not draft approval requests — only Admin does.
    resp = send("AGT-002", "APPROVAL_REQUEST",
                {"action": "deploy", "target_resource": "production",
                 "level": 3, "expires_at": "2026-12-03T00:00:00Z"},
                agent_headers("AGT-002"))
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "POLICY_DENIED"
    # Admin may request approval for a sensitive operation — at
    # level 3. Below level 3 it is refused.
    resp = send("AGT-001", "APPROVAL_REQUEST",
                {"action": "deploy", "target_resource": "production",
                 "level": 2, "expires_at": "2026-12-03T00:00:00Z"},
                agent_headers("AGT-001"))
    assert resp.status_code == 403
    # And a request may never carry a lower level than its task.
    resp = send("AGT-001", "APPROVAL_REQUEST",
                {"action": "execute_task", "target_resource": f"task:{task_id}",
                 "level": 1, "expires_at": "2026-12-03T00:00:00Z"},
                agent_headers("AGT-001"))
    assert resp.status_code == 403
    resp = send("AGT-001", "APPROVAL_REQUEST",
                {"action": "deploy", "target_resource": "production",
                 "level": 3, "expires_at": "2026-12-03T00:00:00Z"},
                agent_headers("AGT-001"))
    assert resp.status_code == 201, resp.text
    assert resp.json()["type"] == "APPROVAL_REQUEST"
    # A coder may not assign tasks over ACCP either.
    resp = send("AGT-002", "TASK_ASSIGN",
                {"instructions": "Do it.", "acceptance_criteria": [],
                 "priority": 3},
                agent_headers("AGT-002"))
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "POLICY_DENIED"


def test_execute_gated_by_policy(app_client, headers):
    app, client = app_client
    project = make_project(client, headers)
    task, owner = drive_to_qa(client, headers, project["id"],
                              required_capabilities=["code_generation"])
    # drive_to_qa leaves the task IN_QA_REVIEW; start a fresh one
    # for the execute check.
    task2 = make_task(client, headers, project["id"],
                      required_capabilities=["code_generation"])
    assigned = assign(client, headers, task2["id"])
    owner2 = client.get(f"/api/v1/agents/{assigned['owner_agent_id']}",
                        headers=headers).json()["agent_code"]
    claim(client, headers, task2["id"], owner2)
    resp = client.post(f"/api/v1/tasks/{task2['id']}/execute", json={},
                       headers={**headers, **agent_headers(owner2)})
    assert resp.status_code == 200, resp.text
    assert _policy_rows(app, decision="allow", action="execute_task")
    # QA never executes, even on a running task.
    resp = client.post(f"/api/v1/tasks/{task2['id']}/execute", json={},
                       headers={**headers, **agent_headers("AGT-006")})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "POLICY_DENIED"
