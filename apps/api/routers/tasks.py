"""Tasks — /api/v1/tasks (Phase 2, Task Engine, SPEC-1.0 S4/S5).

Implemented: create/list/get/patch, queue, assign, claim, heartbeat,
events, complete, review, sweep-stale, per-task event history,
execute (Phase 3, mock adapters via the Execution Manager).

Phase 5: every mutating endpoint runs the Policy Engine FIRST
(core/policy-engine/engine.py) — the check is part of the
endpoint, not documentation. A denied attempt is 403 + one
POLICY_DENY audit row; an allowed attempt is one POLICY_ALLOW row.
Actor identity (local dev, Supabase Auth replaces it in Phase 3+):
- Assign / release / sweep:  X-Actor-Role: orchestrator
- Claim / heartbeat / complete / progress: X-Actor-Agent: AGT-00N
  (must be the task's named owner)
- Review: X-Actor-Agent: AGT-006 (Muse QA, only)
- Cancel: event payload decided_by must be "mohamed"
- PATCH never changes status, owner or version directly, and
  governance_level can only be raised, never lowered.
- Create / patch with no actor headers keep their Phase 2
  implicit-Orchestrator behaviour; assign / release / sweep
  with no actor headers are 403 (unchanged from Phase 2).
"""

import importlib.util
import pathlib

from fastapi import APIRouter, Depends, Header, Request

from ..auth import get_tenant_id
from ..models import (AssignIn, ClaimIn, CompleteIn, ExecuteIn, ReviewIn,
                      TaskCreate, TaskEventIn, TaskHeartbeatIn, TaskPatch,
                      adapter_result_view, approval_view, event_view,
                      list_response, task_view)
from ..store import Store

router = APIRouter()

_SERVICE_PATH = (pathlib.Path(__file__).resolve().parents[3]
                 / "core" / "task-engine" / "service.py")
_MANAGER_PATH = (pathlib.Path(__file__).resolve().parents[3]
                 / "core" / "execution-manager" / "manager.py")
_POLICY_PATH = (pathlib.Path(__file__).resolve().parents[3]
                / "core" / "policy-engine" / "engine.py")


def _load_service():
    spec = importlib.util.spec_from_file_location("task_engine_service",
                                                  _SERVICE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_manager():
    spec = importlib.util.spec_from_file_location("execution_manager",
                                                  _MANAGER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_policy():
    spec = importlib.util.spec_from_file_location("policy_engine",
                                                  _POLICY_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


svc = _load_service()
exec_mgr = _load_manager()
policy = _load_policy()


def _store(request: Request) -> Store:
    return request.app.state.store


def _deps(store: Store, task_id: str) -> list[str]:
    return [d["depends_on_task_id"] for d in store.task_dependencies
            if d["task_id"] == task_id]


def _view(store: Store, task: dict) -> dict:
    return task_view(task, _deps(store, task["id"]))


def _actor(role: str | None, agent_code: str | None,
           human: str | None, default: str | None = None) -> str:
    """Resolve the caller to a Policy Engine actor string."""
    return policy.resolve_actor(role, agent_code, human, default)


def _owner_code(store: Store, task: dict) -> str | None:
    owner = store.agents.get(task.get("owner_agent_id") or "")
    return owner["agent_code"] if owner else None


def _consume_execution_approval(store: Store, tenant_id: str,
                                task: dict, approval_id: str | None) -> None:
    """After a successful execution start on a level 2/3 task, spend
    the execution approval once. The policy check already validated
    it; a failure here is a real inconsistency and propagates."""
    if task["governance_level"] >= 2 and approval_id:
        scope_action, scope_resource = policy.execution_scope(task)
        policy.approvals.consume_approval(
            store, tenant_id, approval_id, scope_action, scope_resource)


# Task events (record_event) -> Policy Engine action. Unknown event
# types are not mapped: the Task Engine rejects them with 400
# VALIDATION_ERROR, so no policy decision is recorded for a
# malformed request.
_EVENT_ACTIONS = {
    "TASK_PROGRESS": "heartbeat",
    "TASK_BLOCKED": "report_blocked",
    "TASK_UNBLOCKED": "unblock_task",
    "TASK_RESUMED": "claim_task",
    "TASK_CANCELLED": "cancel_task",
}


@router.post("/tasks", status_code=201)
async def create_task(body: TaskCreate, request: Request,
                      tenant_id: str = Depends(get_tenant_id),
                      role: str | None = Header(default=None, alias="X-Actor-Role"),
                      agent_code: str | None = Header(default=None, alias="X-Actor-Agent"),
                      human: str | None = Header(default=None, alias="X-Actor-Human"),
                      idempotency_key: str | None = Header(default=None)):
    store = _store(request)
    payload = body.model_dump()
    cached = store.idempotency_check(tenant_id, "POST /tasks",
                                     idempotency_key, payload)
    if cached is not None:
        return cached[1]
    # Phase 2 behaviour kept: no actor headers means the
    # Orchestrator proposes the task. An agent may only propose
    # (AGT-001); any other agent is denied by the engine.
    actor = _actor(role, agent_code, human, default="ORCHESTRATOR")
    policy.enforce(store, tenant_id, actor, "create_task",
                   task={"id": None,
                         "governance_level": body.governance_level},
                   target_resource=f"project:{body.project_id}")
    row = svc.create_task(store, tenant_id, payload)
    out = _view(store, row)
    store.idempotency_store(tenant_id, "POST /tasks", idempotency_key,
                            payload, 201, out)
    return out


@router.get("/tasks/queue")
async def task_queue(request: Request,
                     tenant_id: str = Depends(get_tenant_id)):
    store = _store(request)
    svc.sweep_stale_leases(store, tenant_id)
    return list_response([_view(store, t)
                          for t in svc.queue(store, tenant_id)])


@router.post("/tasks/sweep-stale")
async def sweep_stale(request: Request,
                      tenant_id: str = Depends(get_tenant_id),
                      role: str | None = Header(default=None, alias="X-Actor-Role"),
                      agent_code: str | None = Header(default=None, alias="X-Actor-Agent"),
                      human: str | None = Header(default=None, alias="X-Actor-Human")):
    actor = _actor(role, agent_code, human)
    store = _store(request)
    policy.enforce(store, tenant_id, actor, "sweep")
    return {"swept": svc.sweep_stale_leases(store, tenant_id)}


@router.get("/tasks")
async def list_tasks(request: Request,
                     tenant_id: str = Depends(get_tenant_id),
                     status: str | None = None,
                     project_id: str | None = None,
                     owner_agent_id: str | None = None):
    store = _store(request)
    svc.refresh_all_readiness(store, tenant_id)
    items = store.list_for_tenant(store.tasks, tenant_id)
    if status is not None:
        items = [t for t in items if t["status"] == status]
    if project_id is not None:
        items = [t for t in items if t["project_id"] == project_id]
    if owner_agent_id is not None:
        items = [t for t in items if t.get("owner_agent_id") == owner_agent_id]
    items.sort(key=lambda t: t["created_at"], reverse=True)
    return list_response([_view(store, t) for t in items])


@router.get("/tasks/{task_id}")
async def get_task(task_id: str, request: Request,
                   tenant_id: str = Depends(get_tenant_id)):
    store = _store(request)
    return _view(store, store.get_task(task_id, tenant_id))


@router.patch("/tasks/{task_id}")
async def patch_task(task_id: str, body: TaskPatch, request: Request,
                     tenant_id: str = Depends(get_tenant_id),
                     role: str | None = Header(default=None, alias="X-Actor-Role"),
                     agent_code: str | None = Header(default=None, alias="X-Actor-Agent"),
                     human: str | None = Header(default=None, alias="X-Actor-Human")):
    store = _store(request)
    task = store.get_task(task_id, tenant_id)
    payload = body.model_dump(exclude_unset=True)
    # Phase 2 behaviour kept: no actor headers means the
    # Orchestrator patches. Agents never patch tasks.
    actor = _actor(role, agent_code, human, default="ORCHESTRATOR")
    policy.enforce(store, tenant_id, actor, "patch_task", task=task)
    new_level = payload.get("governance_level")
    if new_level is not None and new_level < task["governance_level"]:
        policy.deny_with_audit(
            store, tenant_id, actor, "patch_task", task=task,
            code="POLICY_DENIED",
            reason="governance_level can only be raised, never "
                   "lowered by an agent.",
            target_resource=f"task:{task['id']}")
    row = svc.patch_task(store, tenant_id, task, payload)
    return _view(store, row)


@router.post("/tasks/{task_id}/assign")
async def assign_task(task_id: str, body: AssignIn, request: Request,
                      tenant_id: str = Depends(get_tenant_id),
                      role: str | None = Header(default=None, alias="X-Actor-Role"),
                      agent_code: str | None = Header(default=None, alias="X-Actor-Agent"),
                      human: str | None = Header(default=None, alias="X-Actor-Human"),
                      idempotency_key: str | None = Header(default=None)):
    store = _store(request)
    payload = body.model_dump()
    cached = store.idempotency_check(
        tenant_id, f"POST /tasks/{task_id}/assign", idempotency_key, payload)
    if cached is not None:
        return cached[1]
    task = store.get_task(task_id, tenant_id)
    actor = _actor(role, agent_code, human)
    policy.enforce(store, tenant_id, actor, "assign_task", task=task)
    row, assignment = svc.assign_task(store, tenant_id, task,
                                      body.agent_id, body.reason)
    out = _view(store, row)
    out["assignment"] = {"id": assignment["id"],
                         "agent_code": assignment["agent_code"],
                         "score": assignment["score"],
                         "reason": assignment["reason"],
                         "components": assignment["components"]}
    store.idempotency_store(
        tenant_id, f"POST /tasks/{task_id}/assign", idempotency_key,
        payload, 200, out)
    return out


@router.post("/tasks/{task_id}/release")
async def release_task(task_id: str, request: Request,
                       tenant_id: str = Depends(get_tenant_id),
                       role: str | None = Header(default=None, alias="X-Actor-Role"),
                       agent_code: str | None = Header(default=None, alias="X-Actor-Agent"),
                       human: str | None = Header(default=None, alias="X-Actor-Human")):
    actor = _actor(role, agent_code, human)
    store = _store(request)
    task = store.get_task(task_id, tenant_id)
    policy.enforce(store, tenant_id, actor, "release_task", task=task)
    return _view(store, svc.release_task(store, tenant_id, task))


@router.post("/tasks/{task_id}/claim")
async def claim_task(task_id: str, body: ClaimIn, request: Request,
                     tenant_id: str = Depends(get_tenant_id),
                     agent_code: str | None = Header(default=None, alias="X-Actor-Agent"),
                     role: str | None = Header(default=None, alias="X-Actor-Role"),
                     human: str | None = Header(default=None, alias="X-Actor-Human"),
                     idempotency_key: str | None = Header(default=None)):
    store = _store(request)
    payload = body.model_dump()
    cached = store.idempotency_check(
        tenant_id, f"POST /tasks/{task_id}/claim", idempotency_key, payload)
    if cached is not None:
        return cached[1]
    task = store.get_task(task_id, tenant_id)
    actor = _actor(role, agent_code, human)
    policy.enforce(store, tenant_id, actor, "claim_task", task=task,
                   approval_id=body.approval_id)
    row = svc.claim_task(store, tenant_id, task, actor, body.version)
    _consume_execution_approval(store, tenant_id, row, body.approval_id)
    out = _view(store, row)
    store.idempotency_store(
        tenant_id, f"POST /tasks/{task_id}/claim", idempotency_key,
        payload, 200, out)
    return out


@router.post("/tasks/{task_id}/heartbeat")
async def task_heartbeat(task_id: str, body: TaskHeartbeatIn, request: Request,
                         tenant_id: str = Depends(get_tenant_id),
                         agent_code: str | None = Header(default=None, alias="X-Actor-Agent"),
                         role: str | None = Header(default=None, alias="X-Actor-Role"),
                         human: str | None = Header(default=None, alias="X-Actor-Human")):
    actor = _actor(role, agent_code, human)
    store = _store(request)
    task = store.get_task(task_id, tenant_id)
    policy.enforce(store, tenant_id, actor, "heartbeat", task=task)
    return _view(store, svc.task_heartbeat(store, tenant_id, task, actor,
                                           body.note))


@router.post("/tasks/{task_id}/events")
async def record_event(task_id: str, body: TaskEventIn, request: Request,
                       tenant_id: str = Depends(get_tenant_id),
                       agent_code: str | None = Header(default=None, alias="X-Actor-Agent"),
                       human: str | None = Header(default=None, alias="X-Actor-Human"),
                       role: str | None = Header(default=None, alias="X-Actor-Role")):
    store = _store(request)
    task = store.get_task(task_id, tenant_id)
    # Phase 2 behaviour kept: cancel names its human in the payload
    # (decided_by), so the payload is the actor source for cancel
    # when no X-Actor-Human header is present.
    if (role or "").strip().lower() == "orchestrator":
        actor = "ORCHESTRATOR"
    elif agent_code:
        actor = agent_code.strip().upper()
    elif human:
        actor = f"HUMAN:{human.strip().lower()}"
    elif body.event_type == "TASK_CANCELLED":
        actor = f"HUMAN:{str(body.payload.get('decided_by') or '').strip().lower()}"
    else:
        actor = "NONE"
    action = _EVENT_ACTIONS.get(body.event_type)
    approval_id = None
    if action is not None:
        if body.event_type == "TASK_RESUMED":
            approval_id = body.payload.get("approval_id")
        if body.event_type == "TASK_UNBLOCKED" and actor.startswith("AGT-"):
            if actor != _owner_code(store, task):
                policy.deny_with_audit(
                    store, tenant_id, actor, action, task=task,
                    code="POLICY_DENIED",
                    reason="Only the task owner or the Orchestrator "
                           "may unblock a task.")
        policy.enforce(store, tenant_id, actor, action, task=task,
                       approval_id=approval_id)
    if (role or "").strip().lower() == "orchestrator":
        actor_type = "ORCHESTRATOR"
    elif human:
        actor_type = "HUMAN"
    elif agent_code:
        actor_type = "AGENT"
    else:
        actor_type = "SYSTEM"
    result = svc.record_event(store, tenant_id, task, body.event_type,
                              actor_type, agent_code, body.payload)
    if body.event_type == "TASK_RESUMED":
        _consume_execution_approval(store, tenant_id, task, approval_id)
    if isinstance(result, dict) and "event_type" in result:
        return event_view(result)
    return _view(store, result)


@router.post("/tasks/{task_id}/execute")
async def execute_task(task_id: str, body: ExecuteIn, request: Request,
                       tenant_id: str = Depends(get_tenant_id),
                       agent_code: str | None = Header(default=None, alias="X-Actor-Agent"),
                       role: str | None = Header(default=None, alias="X-Actor-Role"),
                       human: str | None = Header(default=None, alias="X-Actor-Human")):
    """Phase 3: run the owner agent's provider adapter on a claimed
    task, inside the lease. Adapter output is evidence, not a state
    change — the task stays IN_PROGRESS until the owner submits.
    A blocked outcome (capability mismatch / timeout) is returned
    as 200 with status "blocked" and the task already BLOCKED.
    Phase 5: the Policy Engine gates execution (the execution
    approval itself was checked and consumed at the claim that
    started this run)."""
    actor = _actor(role, agent_code, human)
    store = _store(request)
    task = store.get_task(task_id, tenant_id)
    policy.enforce(store, tenant_id, actor, "execute_task", task=task)
    result = exec_mgr.execute_task(store, tenant_id, task, actor,
                                   body.provider, body.context)
    return adapter_result_view(result, task["status"])


@router.post("/tasks/{task_id}/complete")
async def complete_task(task_id: str, body: CompleteIn, request: Request,
                        tenant_id: str = Depends(get_tenant_id),
                        agent_code: str | None = Header(default=None, alias="X-Actor-Agent"),
                        role: str | None = Header(default=None, alias="X-Actor-Role"),
                        human: str | None = Header(default=None, alias="X-Actor-Human"),
                        idempotency_key: str | None = Header(default=None)):
    store = _store(request)
    payload = body.model_dump()
    cached = store.idempotency_check(
        tenant_id, f"POST /tasks/{task_id}/complete", idempotency_key, payload)
    if cached is not None:
        return cached[1]
    task = store.get_task(task_id, tenant_id)
    actor = _actor(role, agent_code, human)
    policy.enforce(store, tenant_id, actor, "submit_task", task=task)
    row = svc.complete_task(store, tenant_id, task, actor, body.result_ref,
                            body.result_summary, body.evidence)
    out = _view(store, row)
    store.idempotency_store(
        tenant_id, f"POST /tasks/{task_id}/complete", idempotency_key,
        payload, 200, out)
    return out


@router.post("/tasks/{task_id}/review")
async def review_task(task_id: str, body: ReviewIn, request: Request,
                      tenant_id: str = Depends(get_tenant_id),
                      agent_code: str | None = Header(default=None, alias="X-Actor-Agent"),
                      role: str | None = Header(default=None, alias="X-Actor-Role"),
                      human: str | None = Header(default=None, alias="X-Actor-Human"),
                      idempotency_key: str | None = Header(default=None)):
    store = _store(request)
    payload = body.model_dump()
    cached = store.idempotency_check(
        tenant_id, f"POST /tasks/{task_id}/review", idempotency_key, payload)
    if cached is not None:
        return cached[1]
    task = store.get_task(task_id, tenant_id)
    actor = _actor(role, agent_code, human)
    policy.enforce(store, tenant_id, actor, "review_task", task=task)
    row, approval = svc.review_task(store, tenant_id, task, actor,
                                    body.verdict, body.notes)
    out = _view(store, row)
    if approval is not None:
        out["approval"] = approval_view(approval)
    store.idempotency_store(
        tenant_id, f"POST /tasks/{task_id}/review", idempotency_key,
        payload, 200, out)
    return out


@router.get("/tasks/{task_id}/events")
async def task_events(task_id: str, request: Request,
                      tenant_id: str = Depends(get_tenant_id)):
    store = _store(request)
    task = store.get_task(task_id, tenant_id)
    # State history only: policy audit rows (POLICY_ALLOW /
    # POLICY_DENY) live in the same log but are read via
    # GET /api/v1/audit/policy, not here.
    items = [e for e in store.activity_log
             if e["organization_id"] == tenant_id and e.get("task_id") == task["id"]
             and e["event_type"] not in ("POLICY_ALLOW", "POLICY_DENY")]
    items.sort(key=lambda e: e["created_at"])
    return list_response([event_view(e) for e in items])
