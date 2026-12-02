"""Approvals, event stream and operations report — /api/v1 (Phase 2).

Approvals (SPEC-1.0 S4): decision by a human ONLY, and in this
company that human is Mohamed ONLY (decided_by must be "mohamed").
Hermes — or any agent, or any other human — is never an approver:
any other decided_by is 403 APPROVER_NOT_AUTHORIZED. Approvals are
single-use and scoped to one action/resource; a decided or expired
approval can never be reused.

Event stream and operations report are read-only: reading never
changes anything.
"""

from fastapi import APIRouter, Depends, Header, Request

from ..auth import get_tenant_id
from ..errors import ApiError
from ..models import ApprovalDecisionIn, approval_view, event_view, list_response
from ..store import Store
from .tasks import _store, svc

router = APIRouter()


@router.get("/approvals")
async def list_approvals(request: Request,
                         tenant_id: str = Depends(get_tenant_id),
                         status: str | None = None):
    store = _store(request)
    items = [a for a in store.approvals.values()
             if a["organization_id"] == tenant_id]
    if status is not None:
        items = [a for a in items if a["status"] == status]
    items.sort(key=lambda a: a["created_at"], reverse=True)
    return list_response([approval_view(a) for a in items])


@router.get("/approvals/{approval_id}")
async def get_approval(approval_id: str, request: Request,
                       tenant_id: str = Depends(get_tenant_id)):
    return approval_view(_store(request).get_approval(approval_id, tenant_id))


@router.post("/approvals/{approval_id}/decision")
async def decide_approval(approval_id: str, body: ApprovalDecisionIn,
                          request: Request,
                          tenant_id: str = Depends(get_tenant_id),
                          idempotency_key: str | None = Header(default=None)):
    store = _store(request)
    payload = body.model_dump()
    cached = store.idempotency_check(
        tenant_id, f"POST /approvals/{approval_id}/decision",
        idempotency_key, payload)
    if cached is not None:
        return cached[1]
    approval = store.get_approval(approval_id, tenant_id)
    row = svc.decide_approval(store, tenant_id, approval, body.decision,
                              body.decided_by, body.note)
    out = approval_view(row)
    store.idempotency_store(
        tenant_id, f"POST /approvals/{approval_id}/decision",
        idempotency_key, payload, 200, out)
    return out


@router.get("/events/stream")
async def event_stream(request: Request,
                       tenant_id: str = Depends(get_tenant_id),
                       task_id: str | None = None, limit: int = 50):
    store = _store(request)
    items = [e for e in store.activity_log
             if e["organization_id"] == tenant_id]
    if task_id is not None:
        items = [e for e in items if e.get("task_id") == task_id]
    items.sort(key=lambda e: e["created_at"], reverse=True)
    return list_response([event_view(e) for e in items[:max(limit, 0)]])


@router.get("/reports/operations")
async def operations_report(request: Request,
                            tenant_id: str = Depends(get_tenant_id)):
    store = _store(request)
    return svc.operations_report(store, tenant_id)
