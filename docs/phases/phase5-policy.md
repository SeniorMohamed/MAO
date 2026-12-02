# Phase 5 — Governance & Policy Engine — Design Note

Status: DESIGN ONLY. Written while Phase 2 is being built in the same repo.
Do not implement until Phase 4 is pushed and green.

## Source of truth
- SPEC-1.0 S3 (frozen): Hybrid Autonomy, 3 governance levels;
  per-agent allowed/forbidden matrix in the registry
  (`core/agent-manager/registry.py` — permissions are currently
  DATA ONLY, not enforced).
- `core/policy-engine/README.md` (placeholder), `security/audit/`,
  `security/authorization/` (placeholders), `docs/SECURITY.md`.
- Approver DECIDED 2026-12-02 20:40 EET: **Mohamed ONLY**.
  Hermes in future only through him — never an approver on its own.
  This decision is already recorded in MEMORY.md; Phase 5 encodes it,
  it does not re-decide it.

## Governance levels (SPEC-1.0 S3)
- Level 1 — routine, reversible: Orchestrator may close DONE after
  QA passes, no human approval needed.
- Level 2 — material, hard to reverse: needs a recorded human
  approval (Mohamed) before execution.
- Level 3 — sensitive/irreversible: needs a recorded human approval
  (Mohamed) AND a QA verdict, before execution.
- A task's `governance_level` is set at creation and never lowered
  by an agent. Raising it is allowed (Orchestrator, with event).

## Sensitive operations (always Level 3, always Mohamed)
publish, delete (data/tables), pay, activate (workflow/deployment),
change secrets, change permissions, deploy to production.
No agent — including AGT-001 Muse Admin and AGT-006 Muse QA — may
perform these. Attempt → 403 + audit event. There is no
"admin override" path in code.

## What Phase 5 builds (in order)
1. `core/policy-engine/engine.py` — `PolicyEngine.check(agent,
   action, task) -> Decision(allow|deny, reason, level)`.
   Deny-by-default: anything not explicitly allowed is denied.
   Checks, in order: agent exists and is not UNAVAILABLE →
   action in agent's `allowed` and NOT in `forbidden` → governance
   level of the task → sensitive-operation list → approval present
   and valid (see 2).
2. `core/policy-engine/approvals.py` — approval lifecycle on the
   `approvals` table: create (PENDING, single action + single
   target_resource + level + requested_by + expires_at) → decide
   (APPROVED/REJECTED, `decided_by` MUST be `mohamed`, else 403) →
   consume once (status moves to a terminal consumed state on use;
   reuse → 403) → expire (past `expires_at` → EXPIRED, never usable).
   Approval is scoped: it authorises exactly the recorded action on
   exactly the recorded resource, nothing else.
3. Enforcement points — the engine is called at EVERY endpoint that
   mutates state, not just in docs: task create/assign/claim/start/
   submit/QA verdict/approve/complete/cancel, adapter execute,
   ACCP send. A request that skips the check is a bug, not a feature;
   tests assert the check runs (see below).
4. `security/audit/audit.py` — audit trail: every decision (allow
   and deny) is an activity_log row with actor, action, target,
   level, decision, reason, approval id if any. Denials are logged
   too — a denied attempt is evidence, not silence.
5. API surface: `POST /api/v1/approvals` (request, by Orchestrator/
   Admin proposal), `POST /api/v1/approvals/{id}/decide`
   (`decided_by: mohamed` only), `GET /api/v1/approvals` (list,
   filter by status/task). No endpoint lets an agent approve its own
   work or close a task finally (QA `close_tasks: false`).

## Deliberately NOT in Phase 5
- No second approver, no approver group, no delegation of approval
  to Hermes or any agent. If Mohamed later wants a second approver,
  that is a new human decision, recorded first, then coded.
- No policy change at runtime by an agent. Policy changes are code +
  human review, like every other change.
- No weakening of RLS or tenant isolation to make enforcement easier.

## Tests (must pass before push)
- `tests/unit/test_policy_engine.py`: matrix for all 6 agents ×
  allowed/forbidden actions; deny-by-default for unknown actions;
  sensitive ops denied for every agent.
- `tests/unit/test_approvals.py`: non-Mohamed decide → 403;
  approval reuse → 403; expired approval → 403; wrong-resource
  approval → 403; valid Mohamed approval → one use only.
- `tests/integration/test_policy_enforcement.py`: forbidden action
  blocked at the API even when the caller is the correct agent;
  audit rows exist for every allow AND deny; a Level 3 task cannot
  reach DONE without a recorded Mohamed approval.

## Gate to Phase 6
Full pytest green, commit "Phase 5: Governance & Policy Engine",
pushed to origin main, SHA verified via `git ls-remote origin HEAD`.
