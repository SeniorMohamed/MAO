"""Policy audit — /api/v1/audit (Phase 5).

Read-only view over the POLICY_ALLOW / POLICY_DENY rows in the
append-only activity_log. Every Policy Engine decision — allow
AND deny — is one such row (see security/audit/audit.py).

Filters are exact matches: decision=allow|deny, actor (e.g.
AGT-002, ORCHESTRATOR, HUMAN:mohamed), action (e.g. claim_task),
task_id. Newest first.
"""

from fastapi import APIRouter, Depends, Request

from ..auth import get_tenant_id
from ..models import event_view, list_response
from .tasks import _store, policy

router = APIRouter()


@router.get("/audit/policy")
async def policy_audit(request: Request,
                       tenant_id: str = Depends(get_tenant_id),
                       decision: str | None = None,
                       actor: str | None = None,
                       action: str | None = None,
                       task_id: str | None = None):
    store = _store(request)
    rows = policy.audit.policy_decisions(
        store, tenant_id, decision=decision, actor=actor, action=action,
        task_id=task_id)
    rows.sort(key=lambda r: r["created_at"], reverse=True)
    return list_response([event_view(r) for r in rows])
