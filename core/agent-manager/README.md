# Agent Manager — Phase 1 (built)

Registry of agent identities (SPEC-1.0 ADR-03, S1).

- `registry.py` is the **single source of truth** for the six agents
  (AGT-001 Muse Admin … AGT-006 Muse QA), their departments,
  capabilities and S3 permission matrices. The FastAPI app and the SQL
  seeds derive from it; agent definitions are not duplicated elsewhere.
- Agents are **mock / inactive** in Phase 1: a `provider` name is
  recorded, but no provider session, token or credential exists.
- `operational_status` is IDLE / BUSY / UNAVAILABLE only, derived from
  heartbeat + running tasks. It is never a task state.
- Duplicate `agent_code` inside one organization is rejected (409);
  the same code in a different organization is a different identity.

What is NOT here yet: assignment decisions (Orchestrator, Phase 2–3),
heartbeat-driven availability derivation beyond `last_seen_at`
(Phase 3), and any provider adapter (Phase 3).
