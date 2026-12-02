"""Lease + heartbeat + timeout, at the service level (time control)."""

from datetime import timedelta

from apps.api.store import Store
from tests.conftest import SEED_ORG_ID

import importlib.util
import pathlib

SERVICE_PATH = (pathlib.Path(__file__).resolve().parents[2]
                / "core" / "task-engine" / "service.py")


def _load_service():
    spec = importlib.util.spec_from_file_location("task_engine_service_lease",
                                                  SERVICE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _running_task():
    svc = _load_service()
    store = Store()
    project = next(iter(store.projects.values()), None)
    if project is None:
        project = {"id": "proj-1", "organization_id": SEED_ORG_ID,
                   "name": "P", "status": "PLANNING", "priority": 3}
        store.projects["proj-1"] = project
    task = svc.create_task(store, SEED_ORG_ID, {
        "project_id": project["id"], "title": "Lease task",
        "required_capabilities": ["code_generation"]})
    task, _assignment = svc.assign_task(store, SEED_ORG_ID, task)
    svc.claim_task(store, SEED_ORG_ID, task, "AGT-002")
    return svc, store, task


def test_heartbeat_renews_lease():
    svc, store, task = _running_task()
    first_lease = task["lease_until"]
    assert task["status"] == "IN_PROGRESS"
    svc.task_heartbeat(store, SEED_ORG_ID, task, "AGT-002", note="still going")
    assert task["lease_until"] >= first_lease
    assert task["last_heartbeat_at"] is not None


def test_stale_running_task_blocks_and_counts_attempt():
    svc, store, task = _running_task()
    task["lease_until"] = "2020-01-01T00:00:00Z"
    swept = svc.sweep_stale_leases(store, SEED_ORG_ID)
    assert len(swept) == 1
    assert swept[0]["to"] == "BLOCKED"
    assert swept[0]["escalated"] is False
    assert task["status"] == "BLOCKED"
    assert task["attempt_count"] == 1
    events = [e for e in store.activity_log
              if e["event_type"] == "TASK_STALE"]
    assert len(events) == 1
    assert events[0]["payload"]["blocker_type"] == "lease_expired"


def test_max_attempts_escalates_to_human():
    svc, store, task = _running_task()
    task["attempt_count"] = 2  # one more stale sweep hits the max of 3
    task["lease_until"] = "2020-01-01T00:00:00Z"
    swept = svc.sweep_stale_leases(store, SEED_ORG_ID)
    assert swept[0]["escalated"] is True
    assert task["status"] == "BLOCKED"  # never silently DONE or dropped
    assert task["attempt_count"] == 3


def test_stale_assigned_task_returns_to_ready():
    svc = _load_service()
    store = Store()
    project = {"id": "proj-1", "organization_id": SEED_ORG_ID,
               "name": "P", "status": "PLANNING", "priority": 3}
    store.projects["proj-1"] = project
    task = svc.create_task(store, SEED_ORG_ID, {
        "project_id": project["id"], "title": "Unclaimed",
        "required_capabilities": ["code_generation"]})
    svc.assign_task(store, SEED_ORG_ID, task)
    assert task["status"] == "ASSIGNED"
    task["lease_until"] = "2020-01-01T00:00:00Z"
    swept = svc.sweep_stale_leases(store, SEED_ORG_ID)
    assert swept[0] == {"task_id": task["id"], "from": "ASSIGNED",
                        "to": "READY", "escalated": False}
    assert task["status"] == "READY"
    assert task["owner_agent_id"] is None


def test_heartbeat_defaults_are_frozen():
    svc = _load_service()
    assert svc.HEARTBEAT_INTERVAL_SECONDS == 60
    assert svc.LEASE_MINUTES == 15
    assert svc.LEASE == timedelta(minutes=15)
