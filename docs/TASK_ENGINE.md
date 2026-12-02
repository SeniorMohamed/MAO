# Task Engine — Phase 2 design record (SPEC-1.0)

## Decisions frozen in Phase 2

| Decision | Value | Source |
| --- | --- | --- |
| Heartbeat interval | 60 seconds (expected) | Phase 0 open decision, settled here |
| Execution lease | 15 minutes, renewed by heartbeat / progress | Phase 0 open decision, settled here |
| max_attempts default | 3 | SPEC-1.0 (Phase 0 provisional) |
| Assignment weights | skill 0.40, availability 0.25, quality 0.20, load 0.10, cost 0.05 | 00101.docx §3 formula; weights frozen here |
| Approver | Mohamed ONLY (`decided_by == "mohamed"`) | Human decision 2026-12-02 |
| Hermes | Never an approver; acts only through Mohamed | Human decision 2026-12-02 |
| Approval expiry | 24 hours | Phase 2 default |
| QA quality deltas | approve +0.02, rework -0.05 (clamped 0–1) | Phase 2 default |

## State machine (the 10 states ONLY)

NEW -> READY, CANCELLED · READY -> ASSIGNED, CANCELLED ·
ASSIGNED -> IN_PROGRESS, BLOCKED, READY, CANCELLED ·
IN_PROGRESS -> BLOCKED, IN_QA_REVIEW, CANCELLED ·
BLOCKED -> ASSIGNED, IN_PROGRESS, CANCELLED ·
IN_QA_REVIEW -> AWAITING_APPROVAL, REWORK ·
AWAITING_APPROVAL -> DONE, REWORK ·
REWORK -> IN_PROGRESS, BLOCKED, CANCELLED ·
DONE, CANCELLED terminal.

Notes:
- A task is created NEW (SPEC-1.0 S4 example). It is promoted to
  READY by the Orchestrator's readiness check — which runs inside
  assign, queue and list — once every dependency is DONE (vacuously
  true with no dependencies).
- "Waiting" is not a state: it lives inside BLOCKED with a
  blocker_type. Failure is an event, not a state.
- A parent cannot be submitted while any subtask is open
  (422 TASK_HAS_OPEN_SUBTASKS).
- Level 1 tasks still close through Mohamed in Phase 2. SPEC-1.0
  allows the Orchestrator to close Level 1 after QA; Phase 2 is
  stricter by design (one approver, no exceptions) and records the
  difference here. Relaxing it is a Phase 5 decision, not a bug fix.

## Assignment scoring

score = 0.40*skill + 0.25*availability + 0.20*quality
        - 0.10*load - 0.05*cost

- skill: fraction of required_capabilities the agent holds
  (1.0 when none are required; 0 with requirements = ineligible).
- availability: IDLE 1.0, BUSY 0.3, UNAVAILABLE 0 (ineligible).
- quality: recorded quality_score, mock agents start at 0.8.
- load: running tasks / 5, capped at 1.0.
- cost: 0.0 for all mock agents in Phase 2; the term exists so
  Phase 3+ provider routing can price real executions.
- Ineligible always: AGT-001 Admin (proposes, never executes),
  AGT-006 QA (reviews, never owns execution work), any agent with
  can_execute False. The reason for each assignment is stored on
  the task_assignments record.

## Actor headers (local dev)

- `X-Actor-Role: orchestrator` — assign, release, sweep-stale.
- `X-Actor-Agent: AGT-00N` — claim, heartbeat, complete, progress.
  Must be the task's named owner (except review, which must be
  AGT-006).
- Cancel: event payload `decided_by` must be `mohamed`.
- Supabase Auth replaces all of this in Phase 3+; routers only
  depend on the headers, as in Phase 1.

## Phase 3 additions (Provider Adapters, mock only)

- Execution budget `ADAPTER_TIMEOUT_MS` = 30,000 ms; mock adapters
  finish in 5–49 ms (hash-derived, deterministic).
- `POST /tasks/{id}/execute` — owner only, IN_PROGRESS, inside the
  lease. Adapter output is evidence (`ADAPTER_EXECUTED` event), not
  a state change. Capability mismatch → BLOCKED, no attempt
  consumed; timeout/error → BLOCKED, attempt +1, escalation note at
  max_attempts. Provider defaults to the owner's recorded provider;
  another provider only via Orchestrator-set `fallback_provider`.
- Actor headers: execute takes `X-Actor-Agent` (named owner only).

## Endpoints (SPEC-1.0 S4)

POST/GET /tasks, GET /tasks/queue, GET/PATCH /tasks/{id},
POST /tasks/{id}/assign, /release, /claim, /heartbeat, /events,
/complete, /review, /execute, GET /tasks/{id}/events,
POST /tasks/sweep-stale, GET /api/v1/adapters,
GET /api/v1/adapters/{name}, GET/POST /approvals,
GET /events/stream, GET /reports/operations.
