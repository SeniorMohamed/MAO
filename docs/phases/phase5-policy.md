# Phase 5 — Governance & Policy Engine — Design Note

Status: IMPLEMENTED 2026-12-02 (176 pytest green, uvicorn smoke
test on port 8123: /health + a forbidden-action attempt returning
403 with a POLICY_DENY audit row). Commit "Phase 5: Governance &
Policy Engine" on origin main. Design followed as written, with
the actual values recorded below.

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

## What was actually built (Phase 5, 2026-12-02)

- `core/policy-engine/engine.py` — `check()` (never raises) /
  `enforce()` (logs + raises 403 on deny) / `deny_with_audit()`.
  Canonical action vocabulary (19 actions); per-agent allow sets
  mirroring SPEC-1.0 S3; registry `forbidden` tokens + boolean
  flags cross-checked (forbidden always wins). Sensitive list in
  `approvals.py` (`SENSITIVE_ACTIONS`, 14 spellings). Level 2/3
  execution gate applies at claim (HTTP + ACCP TASK_ACK) and at
  rework resume; the approval is consumed AFTER the state change
  succeeds, so a failed claim never burns an approval.
- `core/policy-engine/approvals.py` — create (PENDING, 24h
  default, max 168h) / validate_for_use / consume_approval /
  expire_overdue. Two single-use mechanisms, kept distinct:
  close approvals single-use by decision (Phase 2: reuse 409,
  expired 422); execution approvals single-use by consumption
  (Phase 5: reuse 403 APPROVAL_ALREADY_USED, expired 403
  APPROVAL_EXPIRED, wrong resource/action 403
  APPROVAL_SCOPE_MISMATCH).
- Enforcement points: every mutating task endpoint, adapter
  execute, ACCP send (per-type action + owner-only types +
  APPROVAL_REQUEST level rules). Actor resolution per endpoint
  keeps Phase 2 legacy defaults: create/patch with no actor
  headers mean the Orchestrator; assign/release/sweep with no
  actor headers are 403; cancel names its human in the payload.
- `security/audit/audit.py` — POLICY_ALLOW / POLICY_DENY rows in
  activity_log; read via `GET /api/v1/audit/policy` and
  `GET /events/stream?event_type=POLICY_DENY`. State-history
  endpoints exclude POLICY_* rows by default so the Phase 2 exact
  event sequence is unchanged.
- API: `POST /api/v1/approvals` (Orchestrator / AGT-001 /
  Mohamed), `POST /api/v1/approvals/{id}/decide` (alias for
  `/decision`, Mohamed only), `GET /api/v1/approvals` (+ task_id
  filter), `GET /api/v1/audit/policy`.
- Migration 004 (`database/migrations/004_policy_consumed_status.sql`,
  SQL only, NOT executed): adds `CONSUMED` to the approvals
  status check + `consumed_at` column.

## Deliberate deviations / decisions (recorded for review)

- Level 1 close keeps the Phase 2 approval step: QA APPROVED →
  AWAITING_APPROVAL → Mohamed decides → DONE. SPEC-1.0 S3 says
  the Orchestrator "may" close a level 1 task after QA with no
  human approval; keeping the recorded approval is stricter, and
  auto-close would have broken the Phase 2 flow and its tests.
  If Mohamed wants level 1 auto-close, that is a new decision.
- Level 3 "QA verdict before execution" is encoded as: the level
  3 execution approval must carry `qa_verdict: APPROVED`
  (APPROVAL_QA_REQUIRED otherwise).
- Policy decisions are logged to activity_log, but the task
  state-history endpoints exclude POLICY_* rows by default (see
  audit README) — otherwise the Phase 2 exact event sequence
  assertion breaks. The rows are in the same log and readable
  via /audit/policy.
- `Decision` is a plain class, not a @dataclass: the repo loads
  this module via importlib without a sys.modules entry, and
  dataclasses require one.
