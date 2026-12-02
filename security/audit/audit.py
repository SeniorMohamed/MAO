"""Audit trail — Phase 5 (SPEC-1.0 S3/S4).

Every Policy Engine decision — allow AND deny — is one row in the
append-only activity_log (the in-memory mirror of the SQL table in
migration 001; the durable schema is SQL only). A denied attempt is
evidence, not silence: denials are logged exactly like allows.

Row shape (same as every other activity_log row):
- event_type: POLICY_ALLOW or POLICY_DENY
- actor_type: ORCHESTRATOR / AGENT / HUMAN / SYSTEM
- task_id / agent_id: set when the decision concerns a task / agent
- payload: {action, target_resource, governance_level, decision,
  reason, approval_id} — everything a reviewer needs, no secrets.

Presentation rule (deliberate, Phase 5): the task state-history
endpoints (GET /tasks/{id}/events and GET /events/stream) show
state transitions only and exclude POLICY_* rows by default, so the
state history stays the exact transition sequence Phase 2 tests
assert. Policy rows are NOT hidden: they live in the same log and
are readable via GET /api/v1/audit/policy and via
GET /events/stream?event_type=POLICY_DENY (or POLICY_ALLOW).
"""

from apps.api.store import new_id, utcnow

POLICY_ALLOW = "POLICY_ALLOW"
POLICY_DENY = "POLICY_DENY"


def _actor_type(actor: str) -> str:
    if actor == "ORCHESTRATOR":
        return "ORCHESTRATOR"
    if isinstance(actor, str) and actor.startswith("AGT-"):
        return "AGENT"
    if isinstance(actor, str) and actor.startswith("HUMAN:"):
        return "HUMAN"
    return "SYSTEM"


def _agent_id(store, tenant_id: str, actor: str):
    if isinstance(actor, str) and actor.startswith("AGT-"):
        for agent in store.agents.values():
            if (agent["agent_code"] == actor
                    and agent["organization_id"] == tenant_id):
                return agent["id"]
    return None


def log_policy_decision(store, org_id: str, *, actor: str, action: str,
                        target_resource: str | None = None,
                        task_id: str | None = None,
                        governance_level: int | None = None,
                        decision: str, reason: str,
                        approval_id: str | None = None) -> dict:
    """Append one POLICY_ALLOW / POLICY_DENY row. `decision` is
    "allow" or "deny". Returns the row. Never raises for a bad
    actor value: an unresolvable actor is logged as SYSTEM."""
    event_type = POLICY_ALLOW if decision == "allow" else POLICY_DENY
    row = {"id": new_id(), "organization_id": org_id,
           "task_id": task_id,
           "agent_id": _agent_id(store, org_id, actor),
           "actor_type": _actor_type(actor),
           "event_type": event_type,
           "from_status": None, "to_status": None,
           "payload": {"action": action,
                       "target_resource": target_resource,
                       "governance_level": governance_level,
                       "decision": decision, "reason": reason,
                       "approval_id": approval_id,
                       "actor": actor},
           "idempotency_key": None, "created_at": utcnow()}
    store.activity_log.append(row)
    return row


def policy_decisions(store, org_id: str, *, decision: str | None = None,
                     actor: str | None = None, action: str | None = None,
                     task_id: str | None = None) -> list[dict]:
    """Policy rows for one tenant, oldest first. Filters are exact
    matches on the recorded payload (decision is "allow"/"deny")."""
    rows = [r for r in store.activity_log
            if r["organization_id"] == org_id
            and r["event_type"] in (POLICY_ALLOW, POLICY_DENY)]
    if decision is not None:
        rows = [r for r in rows
                if r["payload"].get("decision") == decision]
    if actor is not None:
        rows = [r for r in rows
                if r["payload"].get("actor") == actor]
    if action is not None:
        rows = [r for r in rows
                if r["payload"].get("action") == action]
    if task_id is not None:
        rows = [r for r in rows if r.get("task_id") == task_id]
    rows.sort(key=lambda r: r["created_at"])
    return rows
