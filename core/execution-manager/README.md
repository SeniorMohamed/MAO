# Phase 3 — Execution Manager (IMPLEMENTED, mock only)

Agent sessions and execution. Built in Phase 3
(`manager.py`): runs a provider adapter for a task's owner agent
only, inside the lease.

- `execute_task(store, tenant_id, task, agent_code, provider,
  context)` — task must be IN_PROGRESS, caller must be the named
  owner, lease must be live (409 LEASE_EXPIRED otherwise).
- Provider defaults to the owner agent's recorded provider. An
  explicit provider is honoured only when it equals the task's
  `fallback_provider` (Orchestrator-set). Unknown provider is 400
  UNKNOWN_PROVIDER. No silent substitution.
- Capability mismatch → task BLOCKED with a recorded event
  (`capability_mismatch`), attempt counter untouched.
- Adapter timeout / error → attempt counter rises, task BLOCKED
  with a recorded event; at max_attempts an escalation note is
  recorded for human review.
- Success → adapter output is attached as evidence (result_ref /
  result_summary / evidence + full result under `adapter_result`),
  an ADAPTER_EXECUTED event is logged, lease refreshed. No state
  change: the owner still submits, QA still gates.

Adapters live in `core/adapters/` (mock only: `muse`, `hermes`).
No real provider account is linked, no credentials exist.
