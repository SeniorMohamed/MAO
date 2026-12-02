"""Dependencies: gating, cycle detection, parent/child rules."""

import importlib.util
import pathlib
from types import SimpleNamespace

from tests.task_helpers import make_project, make_task

SERVICE_PATH = (pathlib.Path(__file__).resolve().parents[2]
                / "core" / "task-engine" / "service.py")


def _load_service():
    spec = importlib.util.spec_from_file_location("task_engine_service_dep",
                                                  SERVICE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_dependency_gates_assignment(client, headers):
    project = make_project(client, headers)
    first = make_task(client, headers, project["id"],
                      required_capabilities=["code_generation"])
    second = make_task(client, headers, project["id"],
                       required_capabilities=["code_generation"],
                       depends_on=[first["id"]])
    assert second["status"] == "NEW"
    # Dependencies not DONE: not assignable.
    resp = client.post(f"/api/v1/tasks/{second['id']}/assign", json={},
                       headers={**headers, "X-Actor-Role": "orchestrator"})
    assert resp.status_code == 422
    # Finish the first task; the second becomes assignable.
    from tests.task_helpers import assign, claim, complete, review, decide
    assigned = assign(client, headers, first["id"])
    owner = client.get(f"/api/v1/agents/{assigned['owner_agent_id']}",
                       headers=headers).json()["agent_code"]
    claim(client, headers, first["id"], owner)
    complete(client, headers, first["id"], owner)
    reviewed = review(client, headers, first["id"], "APPROVED")
    resp = decide(client, headers, reviewed["approval"]["id"], "APPROVE")
    assert resp.status_code == 200
    assert client.get(f"/api/v1/tasks/{first['id']}",
                      headers=headers).json()["status"] == "DONE"
    assert assign(client, headers, second["id"])["status"] == "ASSIGNED"


def test_cycle_detection_at_service_level():
    svc = _load_service()
    store = SimpleNamespace(task_dependencies=[
        {"task_id": "task-b", "depends_on_task_id": "task-a"},
        {"task_id": "task-a", "depends_on_task_id": "task-new"},
    ])
    try:
        svc._detect_cycle(store, "org", "task-new", ["task-b"])
    except Exception as exc:  # ApiError from the service layer
        assert getattr(exc, "code", "") == "CYCLIC_DEPENDENCY"
        return
    raise AssertionError("cycle was not detected")


def test_parent_cannot_complete_with_open_subtasks(client, headers):
    from tests.task_helpers import assign, claim, complete
    project = make_project(client, headers)
    parent = make_task(client, headers, project["id"],
                       required_capabilities=["code_generation"],
                       title="Parent")
    child = make_task(client, headers, project["id"],
                      required_capabilities=["code_generation"],
                      title="Child", parent_task_id=parent["id"])
    assert child["parent_task_id"] == parent["id"]
    assigned = assign(client, headers, parent["id"])
    owner = client.get(f"/api/v1/agents/{assigned['owner_agent_id']}",
                       headers=headers).json()["agent_code"]
    claim(client, headers, parent["id"], owner)
    resp = client.post(
        f"/api/v1/tasks/{parent['id']}/complete",
        json={"result_ref": "x", "result_summary": "y"},
        headers={**headers, "X-Actor-Agent": owner})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "TASK_HAS_OPEN_SUBTASKS"
