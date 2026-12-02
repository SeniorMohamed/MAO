"""Approvals, event stream and operations report — /api/v1 (Phase 2 + 5).

Approvals (SPEC-1.0 S4): decision by a human ONLY, and in this
company that human is Mohamed ONLY (decided_by must be "mohamed").
Hermes — or any agent, or any other human — is never an approver:
any other decided_by is 403 APPROVER_NOT_AUTHORIZED. Approvals are
single-use and scoped to one action/resource; a decided or expired
approval can never be reused.

Phase 5 additions:
- POST /api/v1/approvals — request an approval (Orchestrator /
  Muse Admin proposal, or Mohamed). The request is PENDING until
  Mohamed decides it via POST /approvals/{id}/decision (kept) or
  its alias POST /approvals/{id}/decide (new).
- GET /api/v1/approvals gains a task_id filter.
- Every decision on this router is a Policy Engine decision: the
  request and the decide are audit-logged (POLICY_ALLOW /
  POLICY_DENY rows in activity_log).
- GET /api/v1/audit/policy (routers/audit.py) reads those rows.

Event stream and operations report are read-only: reading never
changes anything. The stream shows state transitions; policy
audit rows are excluded by default (use ?event_type=POLICY_DENY
or /audit/policy to read them).
"""

import importlib.util
import pathlib

from fastapi import APIRouter, Depends, Header, Request

from ..auth import get_tenant_id
from ..errors import ApiError
from ..models import (ApprovalDecisionIn, ApprovalRequestIn, approval_view,
                      event_view, list_response)
from ..store import Store
from .tasks import _store, policy, svc

router = APIRouter()

_POLICY_APPROVALS = policy.approvals


@router.post("/approvals", status_code=201)
async def request_approval(body: ApprovalRequestIn, request: Request,
                           tenant_id: str = Depends(get_tenant_id),
                           role: str | None = Header(default=None, alias="X-Actor-Role"),
                           agent_code: str | None = Header(default=None, alias="X-Actor-Agent"),
                           human: str | None = Header(default=None, alias="X-Actor-Human"),
                           idempotency_key: str | None = Header(default=None)):
    """Request an approval (PENDING). Only the Orchestrator, Muse
    Admin (who drafts approval requests) or Mohamed may ask; any
    other agent is 403. A requested level below the task's own
    governance level is 403 — approval never lowers governance."""
    store = _store(request)
    payload = body.model_dump()
    cached = store.idempotency_check(tenant_id, "POST /approvals",
                                     idempotency_key, payload)
    if cached is not None:
        return cached[1]
    actor = policy.resolve_actor(role, agent_code, human)
    task = None
    if body.task_id is not None:
        task = store.get_task(body.task_id, tenant_id)
        if body.governance_level < task["governance_level"]:
            policy.deny_with_audit(
                store, tenant_id, actor, "request_approval", task=task,
                code="POLICY_DENIED",
                reason="An approval request cannot carry a lower "
                       "governance level than its task.",
                target_resource=body.target_resource)
    policy.enforce(store, tenant_id, actor, "request_approval", task=task,
                   target_resource=body.target_resource)
    requested_by = (actor.split(":", 1)[1] if actor.startswith("HUMAN:")
                    else actor)
    row = _POLICY_APPROVALS.create_approval(
        store, tenant_id, action=body.action,
        target_resource=body.target_resource, task_id=body.task_id,
        governance_level=body.governance_level,
        requested_by=requested_by, qa_verdict=body.qa_verdict,
        expires_hours=body.expires_hours)
    out = approval_view(row)
    store.idempotency_store(tenant_id, "POST /approvals", idempotency_key,
                            payload, 201, out)
    return out


@router.get("/approvals")
async def list_approvals(request: Request,
                         tenant_id: str = Depends(get_tenant_id),
                         status: str | None = None,
                         task_id: str | None = None):
    store = _store(request)
    items = [a for a in store.approvals.values()
             if a["organization_id"] == tenant_id]
    if status is not None:
        items = [a for a in items if a["status"] == status]
    if task_id is not None:
        items = [a for a in items if a.get("task_id") == task_id]
    items.sort(key=lambda a: a["created_at"], reverse=True)
    return list_response([approval_view(a) for a in items])


@router.get("/approvals/{approval_id}")
async def get_approval(approval_id: str, request: Request,
                       tenant_id: str = Depends(get_tenant_id)):
    return approval_view(_store(request).get_approval(approval_id, tenant_id))


@router.post("/approvals/{approval_id}/decision")
@router.post("/approvals/{approval_id}/decide")
async def decide_approval(approval_id: str, body: ApprovalDecisionIn,
                          request: Request,
                          tenant_id: str = Depends(get_tenant_id),
                          idempotency_key: str | None = Header(default=None)):
    """Mohamed ONLY (decided_by must be "mohamed"). /decide is an
    alias for /decision; both behave identically. The decision is
    audit-logged as a policy decision (allow on success, deny on
    refusal). Phase 2 codes are kept: already-decided is 409,
    expired is 422."""
    store = _store(request)
    payload = body.model_dump()
    cached = store.idempotency_check(
        tenant_id, f"POST /approvals/{approval_id}/decision",
        idempotency_key, payload)
    if cached is not None:
        return cached[1]
    approval = store.get_approval(approval_id, tenant_id)
    actor = f"HUMAN:{(body.decided_by or '').strip().lower()}"
    try:
        row = svc.decide_approval(store, tenant_id, approval, body.decision,
                                  body.decided_by, body.note)
    except ApiError as exc:
        policy.audit.log_policy_decision(
            store, tenant_id, actor=actor, action="decide_approval",
            target_resource=approval["target_resource"],
            task_id=approval.get("task_id"),
            governance_level=approval["governance_level"],
            decision="deny", reason=exc.message,
            approval_id=approval_id)
        raise
    policy.audit.log_policy_decision(
        store, tenant_id, actor=actor, action="decide_approval",
        target_resource=approval["target_resource"],
        task_id=approval.get("task_id"),
        governance_level=approval["governance_level"],
        decision="allow",
        reason=f"Mohamed decided {body.decision} on approval "
               f"{approval_id}.",
        approval_id=approval_id)
    out = approval_view(row)
    store.idempotency_store(
        tenant_id, f"POST /approvals/{approval_id}/decision",
        idempotency_key, payload, 200, out)
    return out


@router.get("/events/stream")
async def event_stream(request: Request,
                       tenant_id: str = Depends(get_tenant_id),
                       task_id: str | None = None, limit: int = 50,
                       event_type: str | None = None):
    store = _store(request)
    items = [e for e in store.activity_log
             if e["organization_id"] == tenant_id]
    if event_type is not None:
        # Explicit filter: policy audit rows are reachable here.
        items = [e for e in items if e["event_type"] == event_type]
    else:
        # Default: state transitions only (see module docstring).
        items = [e for e in items
                 if e["event_type"] not in ("POLICY_ALLOW", "POLICY_DENY")]
    if task_id is not None:
        items = [e for e in items if e.get("task_id") == task_id]
    items.sort(key=lambda e: e["created_at"], reverse=True)
    return list_response([event_view(e) for e in items[:max(limit, 0)]])


@router.get("/reports/operations")
async def operations_report(request: Request,
                            tenant_id: str = Depends(get_tenant_id)):
    store = _store(request)
    return svc.operations_report(store, tenant_id)
