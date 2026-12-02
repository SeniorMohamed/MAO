"""Phase 3 provider adapters (mock only): contract, determinism,
registry, capability negotiation, timeout, forbidden operations."""

import pytest

from core.adapters.base import (ADAPTER_TIMEOUT_MS, AdapterResult,
                                ProviderAdapter, build_mock_result)
from core.adapters.errors import (AdapterError, AdapterTimeout,
                                  CapabilityMismatch, UnknownProvider)
from core.adapters.hermes_mock import HermesMockAdapter
from core.adapters.muse_mock import MuseMockAdapter
from core.adapters.registry import AdapterRegistry, default_registry
from tests.task_helpers import (ORCH, agent_headers, assign, claim,
                               drive_to_claimed, execute, execute_raw,
                               make_project, make_task)


def _task_dict(task_id="task-1", title="Build API endpoint", **overrides):
    task = {"id": task_id, "title": title, "required_capabilities": [],
            "input_data": {}, "attempt_count": 0}
    task.update(overrides)
    return task


# -- contract: every adapter honours the same interface ----------------

@pytest.mark.parametrize("adapter_cls", [MuseMockAdapter, HermesMockAdapter])
def test_adapter_contract(adapter_cls):
    adapter = adapter_cls()
    assert isinstance(adapter, ProviderAdapter)
    assert adapter.name in ("muse", "hermes")
    assert adapter.capabilities()
    assert all(isinstance(c, str) for c in adapter.capabilities())
    assert adapter.health() is True
    result = adapter.execute(_task_dict())
    assert isinstance(result, AdapterResult)
    assert result.status == "ok"
    assert result.provider == adapter.name
    assert result.output_ref.startswith(f"mock://{adapter.name}/tasks/")
    assert result.summary
    assert len(result.evidence) == 3
    assert 5 <= result.duration_ms <= 49
    assert result.attempt == 0
    view = result.to_dict()
    assert set(view) == {"status", "output_ref", "summary", "evidence",
                         "duration_ms", "attempt", "provider"}


def test_adapter_result_rejects_bad_status():
    with pytest.raises(ValueError):
        AdapterResult(status="done")


def test_muse_covers_all_executor_capabilities():
    muse = MuseMockAdapter()
    for cap in ("code_generation", "schema_design", "deployment_preparation",
                "workflow_building", "planning"):
        assert muse.supports(_task_dict(required_capabilities=[cap]))


def test_hermes_capability_set_is_narrower():
    hermes = HermesMockAdapter()
    assert hermes.supports(_task_dict(required_capabilities=["code_generation"]))
    assert not hermes.supports(_task_dict(required_capabilities=["schema_design"]))
    assert not hermes.supports(_task_dict(required_capabilities=["deployment_preparation"]))


def test_supports_reads_input_data_capabilities_too():
    muse = MuseMockAdapter()
    task = _task_dict(input_data={"required_capabilities": ["code_generation"]})
    assert muse.supports(task)
    hermes = HermesMockAdapter()
    task = _task_dict(input_data={"required_capabilities": ["schema_design"]})
    assert not hermes.supports(task)


def test_forbidden_operations_are_refused():
    adapter = MuseMockAdapter()
    for op in ("publish", "delete", "pay", "activate"):
        with pytest.raises(AdapterError):
            adapter.assert_allowed(op)
    adapter.assert_allowed("read")  # ordinary operations are fine


# -- determinism: same task -> same result twice, both mocks -----------

@pytest.mark.parametrize("adapter_cls", [MuseMockAdapter, HermesMockAdapter])
def test_mock_is_deterministic(adapter_cls):
    adapter = adapter_cls()
    task = _task_dict(task_id="task-abc", title="Write tests",
                      required_capabilities=["testing"], attempt_count=2)
    first = adapter.execute(task)
    second = adapter.execute(task)
    assert first.to_dict() == second.to_dict()
    assert first.attempt == 2
    # A different task gets a different result.
    other = adapter.execute(_task_dict(task_id="task-xyz", title="Write tests"))
    assert other.output_ref != first.output_ref


# -- registry: strict lookup, no silent fallback ----------------------

def test_registry_registers_and_lists():
    registry = default_registry()
    assert registry.providers() == ["hermes", "muse"]
    caps = registry.list_capabilities()
    assert set(caps) == {"muse", "hermes"}
    assert "code_generation" in caps["muse"]
    assert "code_generation" in caps["hermes"]
    assert registry.health() == {"hermes": True, "muse": True}
    assert registry.get("muse").name == "muse"
    assert registry.get("HERMES").name == "hermes"  # case-insensitive


def test_registry_unknown_provider_rejected():
    registry = default_registry()
    with pytest.raises(UnknownProvider) as exc:
        registry.get("openai")
    assert exc.value.status == 400
    assert exc.value.code == "UNKNOWN_PROVIDER"
    assert exc.value.details["known_providers"] == ["hermes", "muse"]
    with pytest.raises(UnknownProvider):
        registry.get("")


def test_registry_register_rejects_nameless_adapter():
    registry = AdapterRegistry()

    class Nameless(ProviderAdapter):
        name = ""

        def execute(self, task, context=None):
            return build_mock_result("x", task, context)

    with pytest.raises(ValueError):
        registry.register(Nameless())


# -- API: adapters list is read-only -----------------------------------

def test_api_lists_adapters(client, headers):
    resp = client.get("/api/v1/adapters", headers=headers)
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert [a["name"] for a in items] == ["hermes", "muse"]
    for item in items:
        assert item["mock"] is True
        assert item["healthy"] is True
        assert item["capabilities"]
    assert resp.json()["next_cursor"] is None


def test_api_get_one_adapter_and_unknown_is_400(client, headers):
    resp = client.get("/api/v1/adapters/muse", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["name"] == "muse"
    assert "schema_design" in resp.json()["capabilities"]
    unknown = client.get("/api/v1/adapters/openai", headers=headers)
    assert unknown.status_code == 400
    assert unknown.json()["error"]["code"] == "UNKNOWN_PROVIDER"


def test_api_adapters_has_no_execute_endpoint(client, headers):
    # No standalone execute that bypasses claim/lease/state machine.
    assert client.post("/api/v1/adapters/execute", json={},
                       headers=headers).status_code in (404, 405)
    assert client.post("/api/v1/adapters/muse/execute", json={},
                       headers=headers).status_code in (404, 405)


# -- Execution Manager via the API -------------------------------------

def test_execute_requires_claim_and_owner(client, headers):
    project = make_project(client, headers)
    task = make_task(client, headers, project["id"],
                     required_capabilities=["code_generation"])
    assigned = assign(client, headers, task["id"])
    owner = client.get(f"/api/v1/agents/{assigned['owner_agent_id']}",
                       headers=headers).json()["agent_code"]
    # ASSIGNED, not yet claimed: execution is refused, no state change.
    resp = execute_raw(client, headers, task["id"], owner)
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "INVALID_STATE_TRANSITION"
    claim(client, headers, task["id"], owner)
    # A non-owner may not execute.
    other = "AGT-003" if owner != "AGT-003" else "AGT-004"
    resp = execute_raw(client, headers, task["id"], other)
    assert resp.status_code == 403
    assert client.get(f"/api/v1/tasks/{task['id']}",
                      headers=headers).json()["status"] == "IN_PROGRESS"


def test_execute_unknown_provider_rejected_no_state_change(client, headers):
    project = make_project(client, headers)
    # fallback_provider=openai is rejected at create time already.
    resp = client.post("/api/v1/tasks", json={
        "project_id": project["id"], "title": "Bad fallback",
        "fallback_provider": "openai"}, headers=headers)
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "UNKNOWN_PROVIDER"
    task, owner = drive_to_claimed(
        client, headers, project["id"],
        required_capabilities=["code_generation"])
    # No fallback_provider is recorded on this task, so switching
    # away from the owner's provider (muse) to hermes is refused.
    resp = execute_raw(client, headers, task["id"], owner, provider="hermes")
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
    assert client.get(f"/api/v1/tasks/{task['id']}",
                      headers=headers).json()["status"] == "IN_PROGRESS"


def test_capability_mismatch_blocks_task_with_event(client, headers):
    project = make_project(client, headers)
    # schema_design assigns AGT-004 (muse). Hermes cannot do it, and
    # the task explicitly records hermes as fallback.
    task, owner = drive_to_claimed(
        client, headers, project["id"],
        required_capabilities=["schema_design"],
        fallback_provider="hermes")
    assert owner == "AGT-004"
    result = execute(client, headers, task["id"], owner, provider="hermes")
    assert result["status"] == "blocked"
    assert result["provider"] == "hermes"
    assert result["task_status"] == "BLOCKED"
    after = client.get(f"/api/v1/tasks/{task['id']}", headers=headers).json()
    assert after["status"] == "BLOCKED"
    # A mismatch never ran the adapter: no attempt consumed.
    assert after["attempt_count"] == 0
    events = client.get(f"/api/v1/tasks/{task['id']}/events",
                        headers=headers).json()["items"]
    blocked = [e for e in events if e["event_type"] == "TASK_BLOCKED"]
    assert len(blocked) == 1
    assert blocked[0]["payload"]["blocker_type"] == "capability_mismatch"
    assert "schema_design" in blocked[0]["payload"]["missing_capabilities"]


def test_adapter_timeout_blocks_and_attempt_rises(client, headers):
    project = make_project(client, headers)
    task, owner = drive_to_claimed(
        client, headers, project["id"],
        required_capabilities=["code_generation"])
    result = execute(client, headers, task["id"], owner,
                     context={"simulate_timeout": True})
    assert result["status"] == "blocked"
    assert result["task_status"] == "BLOCKED"
    assert result["duration_ms"] == ADAPTER_TIMEOUT_MS
    after = client.get(f"/api/v1/tasks/{task['id']}", headers=headers).json()
    assert after["status"] == "BLOCKED"
    assert after["attempt_count"] == 1
    events = client.get(f"/api/v1/tasks/{task['id']}/events",
                        headers=headers).json()["items"]
    blocked = [e for e in events if e["event_type"] == "TASK_BLOCKED"]
    assert len(blocked) == 1
    assert blocked[0]["payload"]["blocker_type"] == "adapter_timeout"
    assert blocked[0]["payload"]["attempt_count"] == 1
    assert blocked[0]["payload"]["escalated_to_human"] is False


def test_adapter_timeout_at_max_attempts_escalates(client, headers):
    project = make_project(client, headers)
    task, owner = drive_to_claimed(
        client, headers, project["id"],
        required_capabilities=["code_generation"], max_attempts=1)
    result = execute(client, headers, task["id"], owner,
                     context={"simulate_timeout": True})
    assert result["status"] == "blocked"
    assert result["attempt"] == 1
    events = client.get(f"/api/v1/tasks/{task['id']}/events",
                        headers=headers).json()["items"]
    blocked = [e for e in events if e["event_type"] == "TASK_BLOCKED"]
    assert blocked[0]["payload"]["escalated_to_human"] is True


def test_timeout_error_class_carries_timeout():
    with pytest.raises(AdapterTimeout) as exc:
        build_mock_result("muse", _task_dict(),
                          {"simulate_timeout": True})
    assert exc.value.status == 504
    assert exc.value.code == "ADAPTER_TIMEOUT"
    assert exc.value.timeout_ms == ADAPTER_TIMEOUT_MS


def test_capability_mismatch_error_shape():
    err = CapabilityMismatch("hermes", ["schema_design"],
                             HermesMockAdapter().capabilities())
    assert err.status == 400
    assert err.code == "CAPABILITY_MISMATCH"
    assert err.missing == ["schema_design"]
