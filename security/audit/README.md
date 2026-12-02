# Phase 5 — Audit (IMPLEMENTED 2026-12-02)

Append-only audit log enforcement. `audit.py` writes one
activity_log row per Policy Engine decision
(`log_policy_decision`, event types POLICY_ALLOW / POLICY_DENY)
with actor, action, target, governance level, decision, reason
and approval id when one was used. Denials are logged too.

Read them via `GET /api/v1/audit/policy` (filters: decision,
actor, action, task_id) or `GET /api/v1/events/stream?event_type=
POLICY_DENY`. The task state-history endpoints
(`GET /tasks/{id}/events`, `GET /events/stream` default) show
state transitions only, so the Phase 2 exact event sequence is
unchanged; policy rows live in the same append-only log.
