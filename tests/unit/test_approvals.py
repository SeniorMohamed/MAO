"""Approvals: Mohamed ONLY — Hermes and everyone else are refused."""

from apps.api.store import Store
from tests.conftest import SEED_ORG_ID
from tests.task_helpers import (decide, drive_to_qa, make_project, make_task,
                                review)

import importlib.util
import pathlib

SERVICE_PATH = (pathlib.Path(__file__).resolve().parents[2]
                / "core" / "task-engine" / "service.py")


def _load_service():
    spec = importlib.util.spec_from_file_location(
        "task_engine_service_appr", SERVICE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _awaiting_approval(client, headers):
    project = make_project(client, headers)
    task, _owner = drive_to_qa(client, headers, project["id"],
                               required_capabilities=["code_generation"])
    reviewed = review(client, headers, task["id"], "APPROVED")
    assert reviewed["status"] == "AWAITING_APPROVAL"
    return task, reviewed["approval"]


def test_non_mohamed_approvers_are_rejected(client, headers):
    _task, approval = _awaiting_approval(client, headers)
    for impostor in ("hermes", "admin", "AGT-001", "AGT-006", "mohamed2"):
        resp = decide(client, headers, approval["id"], "APPROVE",
                      decided_by=impostor)
        assert resp.status_code == 403, (impostor, resp.text)
        assert resp.json()["error"]["code"] == "APPROVER_NOT_AUTHORIZED"
    # An empty name never reaches the service: validation rejects it.
    resp = decide(client, headers, approval["id"], "APPROVE", decided_by="")
    assert resp.status_code == 400
    # The approval is still pending after all refusals.
    still = client.get(f"/api/v1/approvals/{approval['id']}",
                       headers=headers).json()
    assert still["status"] == "PENDING"


def test_approval_reuse_is_rejected(client, headers):
    task, approval = _awaiting_approval(client, headers)
    first = decide(client, headers, approval["id"], "APPROVE")
    assert first.status_code == 200
    assert first.json()["status"] == "APPROVED"
    assert client.get(f"/api/v1/tasks/{task['id']}",
                      headers=headers).json()["status"] == "DONE"
    second = decide(client, headers, approval["id"], "APPROVE")
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "APPROVAL_ALREADY_DECIDED"


def test_reject_sends_task_to_rework(client, headers):
    task, approval = _awaiting_approval(client, headers)
    resp = decide(client, headers, approval["id"], "REJECT")
    assert resp.status_code == 200
    assert resp.json()["status"] == "REJECTED"
    assert client.get(f"/api/v1/tasks/{task['id']}",
                      headers=headers).json()["status"] == "REWORK"


def test_expired_approval_cannot_be_decided():
    svc = _load_service()
    store = Store()
    approval = {"id": "appr-1", "organization_id": SEED_ORG_ID,
                "task_id": None, "action": "close_task",
                "target_resource": "task:x", "governance_level": 2,
                "requested_by": "AGT-002", "qa_verdict": "APPROVED",
                "status": "PENDING", "decided_by": None, "decided_at": None,
                "note": None, "expires_at": "2020-01-01T00:00:00Z",
                "created_at": "2020-01-01T00:00:00Z"}
    try:
        svc.decide_approval(store, SEED_ORG_ID, approval, "APPROVE", "mohamed")
    except Exception as exc:
        assert getattr(exc, "code", "") == "APPROVAL_EXPIRED"
        assert approval["status"] == "EXPIRED"
        return
    raise AssertionError("expired approval was decided")


def test_qa_cannot_decide_and_cannot_review_own_work(client, headers):
    project = make_project(client, headers)
    task, _owner = drive_to_qa(client, headers, project["id"],
                               required_capabilities=["code_generation"])
    # Only AGT-006 may review; a coder's verdict is refused.
    resp = client.post(f"/api/v1/tasks/{task['id']}/review",
                       json={"verdict": "APPROVED"},
                       headers={**headers, "X-Actor-Agent": "AGT-002"})
    assert resp.status_code == 403


# -- Phase 5: approval requests + single-use execution approvals -----

from fastapi.testclient import TestClient

from apps.api.main import create_app
from tests.task_helpers import (ORCH, agent_headers, assign, claim, complete,
                                make_task)

ORCH_H = {"X-Actor-Role": "orchestrator"}


def _request_approval(client, headers, action, resource, task_id=None,
                      level=1, qa_verdict=None, actor_headers=None):
    body = {"action": action, "target_resource": resource,
            "governance_level": level}
    if task_id is not None:
        body["task_id"] = task_id
    if qa_verdict is not None:
        body["qa_verdict"] = qa_verdict
    hdrs = dict(headers)
    if actor_headers:
        hdrs.update(actor_headers)
    return client.post("/api/v1/approvals", json=body, headers=hdrs)


def _approve_execution(client, headers, task_id, level=1, qa_verdict=None):
    """Request + Mohamed-approve an execute_task approval for a
    task. Returns the approval dict."""
    resp = _request_approval(client, headers, "execute_task",
                             f"task:{task_id}", task_id=task_id, level=level,
                             qa_verdict=qa_verdict, actor_headers=ORCH_H)
    assert resp.status_code == 201, resp.text
    approval = resp.json()
    decided = decide(client, headers, approval["id"], "APPROVE")
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "APPROVED"
    return decided.json()


def _assigned_level_task(client, headers, project_id, level):
    task = make_task(client, headers, project_id, governance_level=level,
                     required_capabilities=["code_generation"])
    assigned = assign(client, headers, task["id"])
    owner = client.get(f"/api/v1/agents/{assigned['owner_agent_id']}",
                       headers=headers).json()["agent_code"]
    return task, owner


def test_request_approval_orchestrator_and_admin_only(client, headers):
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"])
    # Orchestrator and Muse Admin (drafts approval requests) may ask.
    resp = _request_approval(client, headers, "execute_task",
                             f"task:{task['id']}", task_id=task["id"],
                             level=1, actor_headers=ORCH_H)
    assert resp.status_code == 201, resp.text
    assert resp.json()["status"] == "PENDING"
    resp = _request_approval(client, headers, "execute_task",
                             f"task:{task['id']}", task_id=task["id"],
                             level=1,
                             actor_headers=agent_headers("AGT-001"))
    assert resp.status_code == 201, resp.text
    # Any other agent may not ask; neither may an unidentified caller.
    resp = _request_approval(client, headers, "execute_task",
                             f"task:{task['id']}", task_id=task["id"],
                             level=1,
                             actor_headers=agent_headers("AGT-002"))
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "POLICY_DENIED"
    resp = _request_approval(client, headers, "execute_task",
                             f"task:{task['id']}", task_id=task["id"],
                             level=1)
    assert resp.status_code == 403


def test_request_sensitive_action_is_always_level3(client, headers):
    resp = _request_approval(client, headers, "deploy", "production",
                             level=2, actor_headers=ORCH_H)
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
    resp = _request_approval(client, headers, "deploy", "production",
                             level=3, actor_headers=ORCH_H)
    assert resp.status_code == 201, resp.text
    assert resp.json()["governance_level"] == 3


def test_decide_alias_behaves_like_decision(client, headers):
    _task, approval = _awaiting_approval(client, headers)
    resp = client.post(f"/api/v1/approvals/{approval['id']}/decide",
                       json={"decision": "APPROVE", "decided_by": "hermes"},
                       headers=headers)
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "APPROVER_NOT_AUTHORIZED"
    resp = client.post(f"/api/v1/approvals/{approval['id']}/decide",
                       json={"decision": "APPROVE", "decided_by": "mohamed"},
                       headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "APPROVED"


def test_execution_approval_single_use_via_claim(client, headers):
    project = make_project(client, headers)
    task, owner = _assigned_level_task(client, headers, project["id"], 2)
    # No approval at all: the claim is refused before any state moves.
    resp = client.post(f"/api/v1/tasks/{task['id']}/claim", json={},
                       headers={**headers, **agent_headers(owner)})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "APPROVAL_REQUIRED"
    assert client.get(f"/api/v1/tasks/{task['id']}",
                      headers=headers).json()["status"] == "ASSIGNED"
    # One approved execution approval: exactly one claim.
    approval = _approve_execution(client, headers, task["id"], level=2)
    resp = client.post(f"/api/v1/tasks/{task['id']}/claim",
                       json={"approval_id": approval["id"]},
                       headers={**headers, **agent_headers(owner)})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "IN_PROGRESS"
    spent = client.get(f"/api/v1/approvals/{approval['id']}",
                       headers=headers).json()
    assert spent["status"] == "CONSUMED"
    assert spent["consumed_at"] is not None
    # Reuse on a second level 2 task: 403, never a second execution.
    task2, owner2 = _assigned_level_task(client, headers, project["id"], 2)
    resp = client.post(f"/api/v1/tasks/{task2['id']}/claim",
                       json={"approval_id": approval["id"]},
                       headers={**headers, **agent_headers(owner2)})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "APPROVAL_ALREADY_USED"
    assert client.get(f"/api/v1/tasks/{task2['id']}",
                      headers=headers).json()["status"] == "ASSIGNED"


def test_wrong_resource_approval_rejected_on_claim(client, headers):
    project = make_project(client, headers)
    task, owner = _assigned_level_task(client, headers, project["id"], 2)
    other, _other_owner = _assigned_level_task(client, headers,
                                               project["id"], 2)
    approval = _approve_execution(client, headers, task["id"], level=2)
    resp = client.post(f"/api/v1/tasks/{other['id']}/claim",
                       json={"approval_id": approval["id"]},
                       headers={**headers, **agent_headers(owner)})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "APPROVAL_SCOPE_MISMATCH"


def test_expired_execution_approval_rejected_on_claim():
    app = create_app()
    api = TestClient(app)
    headers = {"X-Organization-Id": SEED_ORG_ID}
    project = make_project(api, headers)
    task, owner = _assigned_level_task(api, headers, project["id"], 2)
    approval = _approve_execution(api, headers, task["id"], level=2)
    # Expire it after Mohamed approved it.
    row = app.state.store.approvals[approval["id"]]
    row["expires_at"] = "2020-01-01T00:00:00Z"
    resp = api.post(f"/api/v1/tasks/{task['id']}/claim",
                    json={"approval_id": approval["id"]},
                    headers={**headers, **agent_headers(owner)})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "APPROVAL_EXPIRED"
    assert app.state.store.approvals[approval["id"]]["status"] == "EXPIRED"


def test_approvals_list_filters_by_task(client, headers):
    project = make_project(client, headers)
    task, _owner = drive_to_qa(client, headers, project["id"],
                               required_capabilities=["code_generation"])
    reviewed = review(client, headers, task["id"], "APPROVED")
    approval = reviewed["approval"]
    listed = client.get("/api/v1/approvals", params={"task_id": task["id"]},
                        headers=headers).json()["items"]
    assert [a["id"] for a in listed] == [approval["id"]]
    listed = client.get(
        "/api/v1/approvals",
        params={"task_id": "00000000-0000-4000-8000-000000000000"},
        headers=headers).json()["items"]
    assert listed == []
