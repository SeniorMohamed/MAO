"""Approval lifecycle — Phase 5 (SPEC-1.0 S3/S4).

The approvals table holds two kinds of single-use record, both
decided by Mohamed ONLY (see core/task-engine/service.py
decide_approval — the decision endpoint, unchanged by Phase 5):

1. Close approvals (action "close_task"), created by the Task
   Engine when QA approves a task. Their single use IS the decision:
   decide once (APPROVED -> DONE, REJECTED -> REWORK); a second
   decision is 409 APPROVAL_ALREADY_DECIDED (Phase 2 behaviour,
   kept verbatim).

2. Execution approvals (e.g. action "execute_task"), created via
   POST /api/v1/approvals by the Orchestrator / Muse Admin proposal
   and decided by Mohamed. Their single use is CONSUMPTION: the
   approval authorises exactly one execution start (one claim) of
   exactly the recorded action on exactly the recorded resource.
   consume_approval() marks the row CONSUMED; any second use is
   403 APPROVAL_ALREADY_USED. This module owns that path.

Rules enforced here (all 403 unless noted):
- Approval is scoped: exactly the recorded action on exactly the
  recorded resource, nothing else (wrong action/resource ->
  403 APPROVAL_SCOPE_MISMATCH).
- PENDING means "not decided yet": it cannot authorise anything
  (403 APPROVAL_NOT_APPROVED). REJECTED can never authorise
  (403 APPROVAL_REJECTED).
- Past expires_at -> the row is marked EXPIRED and can never be
  used (403 APPROVAL_EXPIRED). Default expiry is 24h.
- Sensitive actions are always governance level 3: creating one
  at a lower level is 400 VALIDATION_ERROR.
- Status CONSUMED is a Phase 5 addition: migration 004
  (database/migrations/004_policy_consumed_status.sql, SQL only,
  NOT executed on live Supabase) adds it to the SQL check
  constraint and the consumed_at column.

Deciding (APPROVE/REJECT) stays in the Task Engine service:
decide_approval() is the only function that changes PENDING to
APPROVED/REJECTED, and only Mohamed may call it.
"""

from datetime import datetime, timedelta, timezone

from apps.api.errors import ApiError
from apps.api.store import new_id, utcnow

APPROVAL_EXPIRY_HOURS = 24
MAX_EXPIRY_HOURS = 168  # one week; longer needs a fresh request
ONLY_APPROVER = "mohamed"

# Actions that are always governance level 3 and always need a
# recorded Mohamed approval. No agent performs them, ever.
SENSITIVE_ACTIONS = {
    "publish", "delete", "delete_data", "pay",
    "activate", "activate_workflows", "activate_any_workflow",
    "deploy", "deploy_to_server", "deploy_production",
    "deploy_to_production",
    "change_secrets", "change_permissions",
    "change_secrets_or_permissions",
}


def _parse_dt(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _now_dt() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def _log(store, tenant_id, task_id, event_type, approval_id, payload):
    """Append an approval lifecycle row to activity_log directly
    (same shape as the Task Engine's log_event; this module must
    not import the Task Engine service — the service loads the
    Policy Engine, so importing it back would recurse)."""
    row = {"id": new_id(), "organization_id": tenant_id,
           "task_id": task_id, "agent_id": None, "actor_type": "SYSTEM",
           "event_type": event_type, "from_status": None, "to_status": None,
           "payload": {"approval_id": approval_id, **(payload or {})},
           "idempotency_key": None, "created_at": utcnow()}
    store.activity_log.append(row)
    return row


def create_approval(store, tenant_id: str, *, action: str,
                    target_resource: str, task_id: str | None = None,
                    governance_level: int = 1, requested_by: str,
                    qa_verdict: str | None = None,
                    expires_hours: int = APPROVAL_EXPIRY_HOURS) -> dict:
    """Create a PENDING approval for one action on one resource.
    requested_by must be the Orchestrator, a registered agent code,
    or Mohamed (the router's policy check enforces who may ask;
    this is defence in depth)."""
    action = (action or "").strip()
    target_resource = (target_resource or "").strip()
    if not action:
        raise ApiError(400, "VALIDATION_ERROR",
                       "Approval action is required.", {})
    if not target_resource:
        raise ApiError(400, "VALIDATION_ERROR",
                       "Approval target_resource is required.", {})
    if governance_level not in (1, 2, 3):
        raise ApiError(400, "VALIDATION_ERROR",
                       "governance_level must be 1, 2 or 3.",
                       {"governance_level": governance_level})
    if action in SENSITIVE_ACTIONS and governance_level != 3:
        raise ApiError(400, "VALIDATION_ERROR",
                       "Sensitive operations are always governance "
                       "level 3.",
                       {"action": action,
                        "governance_level": governance_level})
    if not (1 <= expires_hours <= MAX_EXPIRY_HOURS):
        raise ApiError(400, "VALIDATION_ERROR",
                       "expires_hours must be between 1 and 168.",
                       {"expires_hours": expires_hours})
    known = {"ORCHESTRATOR", ONLY_APPROVER}
    known |= {a["agent_code"] for a in store.agents.values()
              if a["organization_id"] == tenant_id}
    if (requested_by or "").strip() not in known:
        raise ApiError(403, "FORBIDDEN",
                       "Unknown approval requester.",
                       {"requested_by": requested_by})
    if qa_verdict is not None and qa_verdict not in ("APPROVED", "REWORK"):
        raise ApiError(400, "VALIDATION_ERROR",
                       "qa_verdict must be APPROVED or REWORK.",
                       {"qa_verdict": qa_verdict})
    row = {"id": new_id(), "organization_id": tenant_id,
           "task_id": task_id, "action": action,
           "target_resource": target_resource,
           "governance_level": governance_level,
           "requested_by": requested_by,
           "qa_verdict": qa_verdict, "status": "PENDING",
           "decided_by": None, "decided_at": None, "note": None,
           "consumed_at": None,
           "expires_at": _iso(_now_dt() + timedelta(hours=expires_hours)),
           "created_at": utcnow()}
    store.approvals[row["id"]] = row
    _log(store, tenant_id, task_id, "APPROVAL_REQUESTED", row["id"],
         {"action": action, "target_resource": target_resource,
          "governance_level": governance_level,
          "requested_by": requested_by})
    return row


def validate_for_use(store, tenant_id: str, approval_id: str,
                     action: str, target_resource: str) -> dict:
    """Return the approval row iff it is APPROVED, unexpired,
    unconsumed, and scoped to exactly this action + resource.
    Every failure is 403 (the caller logs the denial). An expired
    row is marked EXPIRED as a side effect."""
    approval = store.get_approval(approval_id, tenant_id)
    status = approval["status"]
    if status == "PENDING":
        raise ApiError(403, "APPROVAL_NOT_APPROVED",
                       "This approval has not been decided yet; a "
                       "PENDING approval authorises nothing.",
                       {"approval_id": approval_id, "status": status})
    if status == "REJECTED":
        raise ApiError(403, "APPROVAL_REJECTED",
                       "This approval was rejected by Mohamed.",
                       {"approval_id": approval_id})
    if status == "CONSUMED":
        raise ApiError(403, "APPROVAL_ALREADY_USED",
                       "This approval has already been used once and "
                       "cannot be reused.",
                       {"approval_id": approval_id})
    if status == "EXPIRED":
        raise ApiError(403, "APPROVAL_EXPIRED",
                       "This approval expired before use.",
                       {"approval_id": approval_id,
                        "expires_at": approval.get("expires_at")})
    if status != "APPROVED":
        raise ApiError(403, "APPROVAL_NOT_USABLE",
                       "This approval cannot authorise an action.",
                       {"approval_id": approval_id, "status": status})
    if (approval.get("expires_at")
            and _parse_dt(approval["expires_at"]) <= _now_dt()):
        approval["status"] = "EXPIRED"
        raise ApiError(403, "APPROVAL_EXPIRED",
                       "This approval expired before use.",
                       {"approval_id": approval_id,
                        "expires_at": approval["expires_at"]})
    if approval["action"] != action:
        raise ApiError(403, "APPROVAL_SCOPE_MISMATCH",
                       "This approval authorises a different action.",
                       {"approval_id": approval_id,
                        "approved_action": approval["action"],
                        "requested_action": action})
    if approval["target_resource"] != target_resource:
        raise ApiError(403, "APPROVAL_SCOPE_MISMATCH",
                       "This approval authorises a different resource.",
                       {"approval_id": approval_id,
                        "approved_resource": approval["target_resource"],
                        "requested_resource": target_resource})
    return approval


def consume_approval(store, tenant_id: str, approval_id: str,
                     action: str, target_resource: str) -> dict:
    """Validate (see above) and mark the approval CONSUMED — its
    one and only use. A second consume is 403 APPROVAL_ALREADY_USED.
    Returns the consumed row."""
    approval = validate_for_use(store, tenant_id, approval_id,
                                action, target_resource)
    approval["status"] = "CONSUMED"
    approval["consumed_at"] = utcnow()
    _log(store, tenant_id, approval.get("task_id"), "APPROVAL_CONSUMED",
         approval["id"],
         {"action": action, "target_resource": target_resource})
    return approval


def expire_overdue(store, tenant_id: str, now=None) -> list[dict]:
    """Mark every PENDING approval past expires_at as EXPIRED.
    Returns the expired rows. Expired rows are never usable."""
    now = now or _now_dt()
    expired = []
    for approval in store.approvals.values():
        if approval["organization_id"] != tenant_id:
            continue
        if approval["status"] != "PENDING":
            continue
        if (approval.get("expires_at")
                and _parse_dt(approval["expires_at"]) <= now):
            approval["status"] = "EXPIRED"
            expired.append(approval)
    return expired
