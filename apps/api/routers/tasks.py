"""Tasks — /api/v1/tasks (Phase 2, Task Engine, SPEC-1.0 S4/S5).

Implemented: create/list/get/patch, queue, assign, claim, heartbeat,
events, complete, review, sweep-stale, per-task event history,
execute (Phase 3, mock adapters via the Execution Manager).
NOT implemented: ACCP transport (Phase 4), Policy Engine
enforcement (Phase 5).

Actor identity (local dev, Supabase Auth replaces it in Phase 3+):
- Assign / release / sweep:  X-Actor-Role: orchestrator
- Claim / heartbeat / complete / progress: X-Actor-Agent: AGT-00N
  (must be the task's named owner)
- Review: X-Actor-Agent: AGT-006 (Muse QA, only)
- Cancel: event payload decided_by must be "mohamed"
- PATCH never changes status, owner or version directly.
"""

import importlib.util
import pathlib

from fastapi import APIRouter, Depends, Header, Request

from ..auth import get_tenant_id
from ..errors import ApiError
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


svc = _load_service()
exec_mgr = _load_manager()


def _store(request: Request) -> Store:
    return request.app.state.store


def _deps(store: Store, task_id: str) -> list[str]:
    return [d["depends_on_task_id"] for d in store.task_dependencies
            if d["task_id"] == task_id]


def _view(store: Store, task: dict) -> dict:
    return task_view(task, _deps(store, task["id"]))


def _require_orchestrator(role: str | None):
    if (role or "").strip().lower() != "orchestrator":
        raise ApiError(403, "FORBIDDEN",
                       "Only the Orchestrator may perform this operation.",
                       {"required_actor": "orchestrator"})


def _require_agent(agent_code: str | None) -> str:
    if not agent_code:
        raise ApiError(403, "FORBIDDEN",
                       "This operation requires X-Actor-Agent.",
                       {"required_header": "X-Actor-Agent"})
    return agent_code


@router.post("/tasks", status_code=201)
async def create_task(body: TaskCreate, request: Request,
                      tenant_id: str = Depends(get_tenant_id),
                      idempotency_key: str | None = Header(default=None)):
    store = _store(request)
    payload = body.model_dump()
    cached = store.idempotency_check(tenant_id, "POST /tasks",
                                     idempotency_key, payload)
    if cached is not None:
        return cached[1]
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
                      role: str | None = Header(default=None, alias="X-Actor-Role")):
    _require_orchestrator(role)
    store = _store(request)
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
                     tenant_id: str = Depends(get_tenant_id)):
    store = _store(request)
    task = store.get_task(task_id, tenant_id)
    payload = body.model_dump(exclude_unset=True)
    row = svc.patch_task(store, tenant_id, task, payload)
    return _view(store, row)


@router.post("/tasks/{task_id}/assign")
async def assign_task(task_id: str, body: AssignIn, request: Request,
                      tenant_id: str = Depends(get_tenant_id),
                      role: str | None = Header(default=None, alias="X-Actor-Role"),
                      idempotency_key: str | None = Header(default=None)):
    _require_orchestrator(role)
    store = _store(request)
    payload = body.model_dump()
    cached = store.idempotency_check(
        tenant_id, f"POST /tasks/{task_id}/assign", idempotency_key, payload)
    if cached is not None:
        return cached[1]
    task = store.get_task(task_id, tenant_id)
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
                       role: str | None = Header(default=None, alias="X-Actor-Role")):
    _require_orchestrator(role)
    store = _store(request)
    task = store.get_task(task_id, tenant_id)
    return _view(store, svc.release_task(store, tenant_id, task))


@router.post("/tasks/{task_id}/claim")
async def claim_task(task_id: str, body: ClaimIn, request: Request,
                     tenant_id: str = Depends(get_tenant_id),
                     agent_code: str | None = Header(default=None, alias="X-Actor-Agent"),
                     idempotency_key: str | None = Header(default=None)):
    code = _require_agent(agent_code)
    store = _store(request)
    payload = body.model_dump()
    cached = store.idempotency_check(
        tenant_id, f"POST /tasks/{task_id}/claim", idempotency_key, payload)
    if cached is not None:
        return cached[1]
    task = store.get_task(task_id, tenant_id)
    row = svc.claim_task(store, tenant_id, task, code, body.version)
    out = _view(store, row)
    store.idempotency_store(
        tenant_id, f"POST /tasks/{task_id}/claim", idempotency_key,
        payload, 200, out)
    return out


@router.post("/tasks/{task_id}/heartbeat")
async def task_heartbeat(task_id: str, body: TaskHeartbeatIn, request: Request,
                         tenant_id: str = Depends(get_tenant_id),
                         agent_code: str | None = Header(default=None, alias="X-Actor-Agent")):
    code = _require_agent(agent_code)
    store = _store(request)
    task = store.get_task(task_id, tenant_id)
    return _view(store, svc.task_heartbeat(store, tenant_id, task, code,
                                           body.note))


@router.post("/tasks/{task_id}/events")
async def record_event(task_id: str, body: TaskEventIn, request: Request,
                       tenant_id: str = Depends(get_tenant_id),
                       agent_code: str | None = Header(default=None, alias="X-Actor-Agent"),
                       human: str | None = Header(default=None, alias="X-Actor-Human"),
                       role: str | None = Header(default=None, alias="X-Actor-Role")):
    store = _store(request)
    task = store.get_task(task_id, tenant_id)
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
    if isinstance(result, dict) and "event_type" in result:
        return event_view(result)
    return _view(store, result)


@router.post("/tasks/{task_id}/execute")
async def execute_task(task_id: str, body: ExecuteIn, request: Request,
                       tenant_id: str = Depends(get_tenant_id),
                       agent_code: str | None = Header(default=None, alias="X-Actor-Agent")):
    """Phase 3: run the owner agent's provider adapter on a claimed
    task, inside the lease. Adapter output is evidence, not a state
    change — the task stays IN_PROGRESS until the owner submits.
    A blocked outcome (capability mismatch / timeout) is returned
    as 200 with status "blocked" and the task already BLOCKED."""
    code = _require_agent(agent_code)
    store = _store(request)
    task = store.get_task(task_id, tenant_id)
    result = exec_mgr.execute_task(store, tenant_id, task, code,
                                   body.provider, body.context)
    return adapter_result_view(result, task["status"])


@router.post("/tasks/{task_id}/complete")
async def complete_task(task_id: str, body: CompleteIn, request: Request,
                        tenant_id: str = Depends(get_tenant_id),
                        agent_code: str | None = Header(default=None, alias="X-Actor-Agent"),
                        idempotency_key: str | None = Header(default=None)):
    code = _require_agent(agent_code)
    store = _store(request)
    payload = body.model_dump()
    cached = store.idempotency_check(
        tenant_id, f"POST /tasks/{task_id}/complete", idempotency_key, payload)
    if cached is not None:
        return cached[1]
    task = store.get_task(task_id, tenant_id)
    row = svc.complete_task(store, tenant_id, task, code, body.result_ref,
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
                      idempotency_key: str | None = Header(default=None)):
    code = _require_agent(agent_code)
    store = _store(request)
    payload = body.model_dump()
    cached = store.idempotency_check(
        tenant_id, f"POST /tasks/{task_id}/review", idempotency_key, payload)
    if cached is not None:
        return cached[1]
    task = store.get_task(task_id, tenant_id)
    row, approval = svc.review_task(store, tenant_id, task, code,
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
    items = [e for e in store.activity_log
             if e["organization_id"] == tenant_id and e.get("task_id") == task["id"]]
    items.sort(key=lambda e: e["created_at"])
    return list_response([event_view(e) for e in items])
