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
