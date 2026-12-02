# AI Company — Phase 4: ACCP/1.0 Communication

A centrally orchestrated, human-governed organization of specialized
AI agents (SPEC-1.0, frozen in `../your_files/ai-company-phase0-spec/`).
Phase 1 built the Company Core; Phase 2 added the Task Engine;
Phase 3 added provider adapters (mock only); Phase 4 adds the
ACCP/1.0 communication protocol — every message between the system
and an agent, or between agents, is one recorded ACCP message
routed through the Orchestrator.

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

## What Phase 3 is

- **Provider adapters** (`core/adapters/`): `ProviderAdapter` ABC
  (`name`, `capabilities()`, `supports(task)`, `execute(task,
  context)`, `health()`), `AdapterResult` (`ok|failed|blocked`,
  `output_ref`, `summary`, `evidence`, `duration_ms`, `attempt`),
  `AdapterRegistry` (strict lookup — unknown provider is 400
  UNKNOWN_PROVIDER, no silent fallback), errors (`AdapterError`,
  `UnknownProvider`, `CapabilityMismatch`, `AdapterTimeout`).
- **Mock adapters only**: `muse` (full executor capability set)
  and `hermes` (narrower: code + workflow work, no schema design,
  migrations, deployment or infrastructure). Deterministic mock
  results keyed by task id (SHA-256, no randomness, no network);
  same task → same result. Execution budget 30,000 ms
  (`ADAPTER_TIMEOUT_MS`); mocks finish in 5–49 ms (hash-derived).
- **Execution Manager** (`core/execution-manager/manager.py`):
  adapter runs for the task's owner agent only, inside the lease
  (409 LEASE_EXPIRED otherwise). Provider defaults to the owner
  agent's recorded provider; any other provider needs
  `fallback_provider` recorded on the task by the Orchestrator.
  Capability mismatch → task BLOCKED with a recorded event, no
  attempt consumed. Timeout/error → attempt counter rises, task
  BLOCKED with a recorded event, escalation note at max_attempts.
  Success → output attached as evidence (`ADAPTER_EXECUTED` event),
  no state change: submit still moves IN_PROGRESS → IN_QA_REVIEW,
  QA still gates.
- **API**: `GET /api/v1/adapters` (read-only list + capabilities),
  `GET /api/v1/adapters/{name}` (unknown → 400 UNKNOWN_PROVIDER),
  `POST /tasks/{id}/execute` (owner only, claimed task, inside the
  lease). No standalone execute endpoint bypassing the state machine.
- **Hermes is a provider only**: it executes assigned work, NEVER
  approves, never assigns, never changes governance. Approver is
  Mohamed ONLY.
- **10-state machine, RLS and approval model unchanged.**

## What Phase 4 is

- **Envelope** (`protocols/accp/envelope.py`): the 9 mandatory
  fields exactly as SPEC-1.0 S2 names them — `protocol`,
  `message_id`, `correlation_id`, `idempotency_key`, `from`, `to`,
  `type`, `payload`, `created_at` — protocol version `ACCP/1.0`
  only. Missing / wrong field or version → 400, nothing routed.
  `task_id` is required per type (all types except a general
  `SYSTEM_ALERT`); `requires_ack` defaults true for `TASK_ASSIGN`
  and `APPROVAL_REQUEST`, false otherwise.
- **Message types** (`protocols/accp/types.py`): the 10 types as an
  enum, each with its required payload schema from SPEC-1.0 S2
  (e.g. `TASK_ASSIGN`: instructions + acceptance_criteria +
  priority; `TASK_COMPLETED`: artifact_refs + result_summary +
  evidence; `APPROVAL_REQUEST`: action + target_resource + level
  + expires_at). Payload text is data, never an instruction.
- **Routing** (`protocols/accp/router.py`): Orchestrator-only.
  Agent → agent, agent → HUMAN and HUMAN → agent are 403
  `DIRECT_AGENT_MESSAGE_FORBIDDEN` — no direct channel, ever.
  Every routed message is persisted as activity_log events
  (send + delivery).
- **ACK before work** (`protocols/accp/ack.py`): `TASK_ASSIGN` is
  not work until `TASK_ACK` arrives from the named owner. ACK
  window = the 15-minute Phase 2 lease (the design note's
  provisional 5 minutes was NOT adopted — Phase 2 fixed the ACK
  deadline as the lease, and two different deadlines would
  contradict). No ACK → assignment released to READY, event
  logged, reassignment by Orchestrator only. Declined ACK →
  released to READY. Late ACK → 422 `ACK_TIMEOUT`.
- **Heartbeat + lease** (`protocols/accp/heartbeat.py`): heartbeat
  every 60s, lease 15 min (Phase 2 values, unchanged). Lease
  renewal is explicit only (heartbeat or `TASK_PROGRESS`), never
  automatic on any message. Missed heartbeat past the lease →
  owner UNAVAILABLE, task BLOCKED, event + `SYSTEM_ALERT` to the
  Orchestrator.
- **Idempotency** (`protocols/accp/idempotency.py`): same
  idempotency key + same body → same result, no duplicate side
  effect; same key + different body → 409. Keys live in
  activity_log (migration 001 index); message_id and created_at
  are excluded from the body hash (a resend carries a new
  message_id).
- **API** (`apps/api/routers/accp.py`): `POST /api/v1/accp/messages`
  (send, Orchestrator routes), `GET /api/v1/accp/messages?task_id=…`
  (read-only inbox: the caller's own messages; Orchestrator sees
  all), `POST /api/v1/accp/messages/{id}/ack` (acknowledge a
  TASK_ASSIGN), `POST /api/v1/accp/sweep` (Orchestrator-only
  ACK-timeout + heartbeat sweep). All under the SPEC-1.0 error
  envelope, tenant header, Idempotency-Key on writes. ACCP carries
  messages; the Task Engine still owns state, the Policy Engine
  (Phase 5) still owns permission.

## What is deliberately NOT built

- Provider execution / adapters, any real Muse/Hermes/OpenAI account
  — **Phase 3 is mock only**; a real account needs a human decision
  and credentials held outside the repo.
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

Phase 3 (provider adapters, mock only) is implemented; it starts
only on a human go-ahead for any real account. No real account is
ever linked by a build step.

Phase 4 (ACCP/1.0) is implemented and green (146 pytest, uvicorn
smoke test on port 8123: /health + ACCP assign/ack round trip).
Next is Phase 5 (Policy Engine) — see `docs/phases/phase5-policy.md`.
