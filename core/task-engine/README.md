# Phase 2 — Task Engine

Built in Phase 2 (SPEC-1.0 S4/S5). Code: `service.py` (logic),
`states.py` (frozen 10-state machine), `assignment.py` (scoring).
API: `apps/api/routers/tasks.py` + `approvals.py`.

## What it does

- Tasks: create (status NEW only), list/get/patch. PATCH never
  changes status, owner or version directly.
- State machine — the 10 states ONLY, with the frozen transition
  table in `states.py`. Illegal moves are 400 INVALID_STATE_TRANSITION.
- Dependencies: FINISH_TO_START; a task becomes READY only when all
  its dependencies are DONE; cycle detection on create.
- Assignment Engine: score = 0.40*skill + 0.25*availability +
  0.20*quality - 0.10*load - 0.05*cost. Admin (AGT-001) and QA
  (AGT-006) never execute. One owner, one ACTIVE assignment; claim
  is atomic (second claim is 409 ALREADY_CLAIMED).
- Queue: READY tasks ordered by priority, then created_at.
- Lease + heartbeat: heartbeat expected every 60s, lease 15 minutes.
  A stale running task goes BLOCKED with an event; at max_attempts
  (default 3) it stays BLOCKED with an escalation note for human
  review — it never fails silently and never auto-completes.
- QA handoff: submit -> IN_QA_REVIEW, QA verdict APPROVED ->
  AWAITING_APPROVAL (+ approval record) or REWORK. QA never modifies
  the output and never closes a task.
- Approvals: Mohamed ONLY (decided_by must be "mohamed"). Hermes —
  or any agent or other human — is never an approver (403
  APPROVER_NOT_AUTHORIZED). Approvals are single-use, scoped to one
  action/resource, expire after 24h.
- Event log: every create/assign/claim/start/progress/block/QA/
  approval/rework/done/cancel is one activity_log row with from/to
  status; POST writes honour Idempotency-Key.

## What is NOT built yet

- Provider execution (Phase 3): no real agent runs a task; all
  agents are mock. Assignment picks a mock agent; claiming is a
  simulated claim.
- ACCP transport (Phase 4): events are API calls, not ACCP messages.
- Policy Engine (Phase 5): governance levels are recorded and QA +
  approval gates are enforced, but there is no policy rule engine.
- Dashboard / Telegram / n8n (Phase 6).
