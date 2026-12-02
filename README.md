# AI Company — Phase 2: Task Management

A centrally orchestrated, human-governed organization of specialized
AI agents (SPEC-1.0, frozen in `../your_files/ai-company-phase0-spec/`).
Phase 1 built the Company Core; Phase 2 adds the Task Engine. All
agents are still mock — no real work runs yet.

> **Live:** GitHub `SeniorMohamed/ai-company` (main) and Supabase
> project `ai-company` (ref `ghfykegohoakwrbnvkei`, eu-west-1) hold
> the Phase 1 core. Migration 003 is SQL only and has NOT been
> executed against the live database. No real Muse account is linked,
> no secrets anywhere in this repo.

## What Phase 2 is

- **Task Engine** (`core/task-engine/` + `apps/api/routers/tasks.py`,
  `approvals.py`): create/list/get/patch tasks, parent/child tasks,
  priority, due dates, input/expected output/acceptance criteria,
  attempt_count/max_attempts=3, optimistic concurrency (`version`).
- **State machine** (the 10 states ONLY, frozen in
  `core/task-engine/states.py`): illegal moves are 400
  INVALID_STATE_TRANSITION; every transition is one activity_log row.
- **Dependencies**: FINISH_TO_START; a task becomes READY only when
  all dependencies are DONE; cycle detection on create.
- **Assignment Engine**: score = 0.40*skill + 0.25*availability +
  0.20*quality - 0.10*load - 0.05*cost, reason recorded per
  assignment; Admin and QA never execute; atomic claim (second claim
  is 409 ALREADY_CLAIMED).
- **Queue**: READY tasks ordered by priority, then created_at.
- **Lease + heartbeat**: heartbeat expected every 60s, lease
  15 minutes; stale running tasks go BLOCKED with an event and, at
  max_attempts, an escalation note for human review.
- **QA handoff**: submit -> IN_QA_REVIEW; QA APPROVED ->
  AWAITING_APPROVAL (+ approval record) or REWORK. QA never modifies
  output and never closes a task.
- **Approvals**: Mohamed ONLY (`decided_by` must be `mohamed`).
  Hermes — or any agent or other human — is never an approver.
  Approvals are single-use, scoped to one action/resource, expire
  after 24h.
- **Migration 003** (`database/migrations/003_task_assignments_locks.sql`):
  `task_assignments` + `execution_locks`, SQL only, not executed.

## What is deliberately NOT built

- Provider execution / adapters, any real Muse/Hermes/OpenAI account
  — **Phase 3**, and only after mock-agent tests pass.
- ACCP protocol implementation — **Phase 4** (spec frozen in SPEC-1.0 S2).
- Policy Engine, approvals enforcement, audit service — **Phase 5**.
- Web dashboard, Telegram bot, n8n workflows — **Phase 6**.
- Any deployment, domain or hosting — **Phase 6**.

## Run locally

```bash
cd ai-company
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn apps.api.main:app --reload --port 8123
```

Health: `curl http://127.0.0.1:8000/health`

Tenant header (local-dev stand-in for Supabase Auth, see
`apps/api/auth.py`): every `/api/v1` call needs
`X-Organization-Id`. The seeded organization id is
`ea66e488-abf7-5321-85f5-8592bb0464a0` (slug `ai-company`).

```bash
curl -H "X-Organization-Id: ea66e488-abf7-5321-85f5-8592bb0464a0" \
  http://127.0.0.1:8000/api/v1/agents
```

## Run tests

```bash
.venv/bin/python -m pytest -v
```

Tests use a fresh in-memory app per test module; no network, no
database, no credentials.

## The next gate — human decisions required

Phase 2 is accepted **only after human review** (Mohamed reviews in
the morning). After acceptance:

1. **Migration 003** — a human applies
   `database/migrations/003_task_assignments_locks.sql` in the
   Supabase SQL Editor and verifies the two new tables.
2. **Pilot project** — the first real project and which agent starts
   it (still open since Phase 0; needed before Phase 3).
3. **Approver** — decided: Mohamed ONLY. Hermes in future acts only
   through Mohamed, never as an approver on its own.

Phase 3 (provider adapters, mock only) starts only on a human
go-ahead. No real account is ever linked by a build step.
