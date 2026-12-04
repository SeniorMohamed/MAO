# MAO — Multi-Agent Orchestration (Phase 7: Production readiness, no deploy)

A centrally orchestrated, human-governed organization of specialized
AI agents (SPEC-1.0, frozen in `../your_files/ai-company-phase0-spec/`).
Phase 1 built the Company Core; Phase 2 added the Task Engine;
Phase 3 added provider adapters (mock only); Phase 4 added the
ACCP/1.0 communication protocol; Phase 5 enforces governance —
the per-agent permission matrix is no longer data only, approvals
gate execution, and every policy decision is audited; Phase 6 adds
read-only observability — dashboard, Telegram notifications, n8n
notification workflows (all disabled), and an agent health
endpoint; Phase 7 prepares production deployment — prod compose
profile, readiness checks, backup/restore notes, security
checklist, scaling notes, runbook. **Nothing is deployed.**

> **Live:** GitHub `SeniorMohamed/MAO` (main) and Supabase
> project `ai-company` (ref `ghfykegohoakwrbnvkei`, eu-west-1) hold
> the Phase 1 core. Migration 003 is SQL only and has NOT been
> executed against the live database. No real Muse account is linked,
> no secrets anywhere in this repo.

## MAO tool set

Multi-Agent Orchestration runs on nine tools (Phase 3 adapters are
**mock only** — no real account for any of them is linked, and no
live call is made):

- Hermes
- ZeroClaw
- QwenPaw
- Codex
- Claude Code
- OpenClaw
- Orca
- DeerFlow
- CrewAI

The six registered agents (AGT-001 Muse Admin, AGT-002 Muse Coder,
AGT-003 Muse n8n, AGT-004 Muse DB, AGT-005 Muse Infra, AGT-006
Muse QA), the 10-state machine, and the governance rules in
SPEC-1.0 are unchanged by the rename. Approver is Mohamed ONLY.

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

## What Phase 5 is

- **Policy Engine** (`core/policy-engine/engine.py`): `check()` /
  `enforce()` over the SPEC-1.0 S3 matrix. Deny-by-default; checks
  in order: actor exists and is not UNAVAILABLE → action in the
  actor's allow set, not in registry `forbidden`, not contradicting
  the boolean flags → sensitive-operation list → governance level
  → approval present and valid. Canonical action vocabulary (19
  actions); AGT-001 proposes/drafts and never executes or assigns;
  AGT-002–005 execute work they own; AGT-006 reviews, never
  executes, never closes a task.
- **Sensitive operations** (always level 3, always Mohamed, no
  agent ever performs them): publish, delete, pay, activate,
  deploy, change secrets, change permissions. Attempt → 403 +
  audit row. There is no "admin override" path in code.
- **Approvals** (`core/policy-engine/approvals.py`): `POST
  /api/v1/approvals` (Orchestrator / Muse Admin proposal, or
  Mohamed; PENDING, single action + single target_resource +
  level + requested_by + expires_at, 24h default, max 168h),
  `POST /approvals/{id}/decision` (kept) and alias `POST
  /approvals/{id}/decide` (Mohamed only), `GET /approvals` (+
  task_id filter). Two single-use mechanisms: close approvals
  single-use by decision (Phase 2: reuse 409, expired 422);
  execution approvals single-use by consumption (reuse 403
  APPROVAL_ALREADY_USED, expired 403 APPROVAL_EXPIRED, wrong
  action/resource 403 APPROVAL_SCOPE_MISMATCH).
- **Governance levels**: level 1 needs nothing to start; level 2
  needs a recorded Mohamed approval before execution starts
  (claim / rework resume), consumed once; level 3 needs that
  approval AND a QA verdict on it. A task's governance_level can
  be raised, never lowered. A level 3 task cannot reach DONE
  without a recorded Mohamed decision (Phase 2 close path,
  unchanged — level 1 also still closes through it; see
  `docs/phases/phase5-policy.md`).
- **Enforcement points**: every mutating task endpoint, adapter
  execute, and every ACCP send (per-type action, owner-only
  types, APPROVAL_REQUEST level rules). A request that skips the
  check is a bug; tests assert the check runs.
- **Audit** (`security/audit/audit.py`): every decision, allow
  AND deny, is one POLICY_ALLOW / POLICY_DENY row in the
  append-only activity_log (actor, action, target, level,
  decision, reason, approval id). Read via `GET
  /api/v1/audit/policy` (filters: decision, actor, action,
  task_id) or `GET /events/stream?event_type=POLICY_DENY`. The
  task state-history endpoints exclude POLICY_* rows by default
  so the Phase 2 exact event sequence is unchanged.
- **Migration 004** (`database/migrations/004_policy_consumed_status.sql`):
  adds `CONSUMED` to the approvals status check + `consumed_at`,
  SQL only, not executed.
- **Approver is Mohamed ONLY** — no second approver, no approver
  group, no delegation to Hermes or any agent, no policy change
  at runtime by an agent.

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

## What Phase 6 is

- **Health endpoint** (`apps/api/routers/health.py`): `GET
  /api/v1/health/agents` — the one status source for the dashboard
  and n8n. Per agent: operational status (IDLE / BUSY /
  UNAVAILABLE), `last_seen_at`, `heartbeat_stale` (stale after
  2 × 60s without a heartbeat), `stale_lease_count`; plus the
  tenant's stale 15-minute leases. Tenant-scoped, read-only.
- **Dashboard** (`apps/dashboard/`, served at `/dashboard/`): a
  minimal static front-end over GET `/api/v1/...` only — task
  board by the 10 states, agent status, activity feed, approvals
  pending/decided. No direct DB access, no writes (StaticFiles
  serves GET/HEAD only; POST is 405), no new auth system. Local
  review only — not deployed anywhere.
- **Telegram bot skeleton** (`apps/telegram-bot/`): notification
  payloads only — task assigned, task blocked, QA verdict,
  approval requested, approval decided, task DONE — plain text,
  no approval buttons. The payload builder refuses any payload
  containing secret-shaped content. Token from the environment
  only (placeholder in `.env.example`). No polling loop or
  webhook yet; status queries (`/status`, `/tasks`, `/approvals`)
  are read-only GET builders.
- **n8n workflows** (`automation/n8n/`): six exported JSON
  workflows, one per event type, Webhook in → Telegram message
  out. All exported DISABLED (`active: false`). Never activated
  in Phase 6, never by code — activation is Mohamed's decision,
  in the n8n UI, after morning review.
- **Deliberately not in Phase 6:** no public deployment, no
  domain, no hosting purchase; no n8n activation, no workflow
  that writes state, no n8n decision-making; no Telegram approval
  buttons — approval stays a recorded API decision by Mohamed
  (Phase 5); no new user accounts or roles.

## What Phase 7 is

- **Production compose profile** (`docker-compose.prod.yml`):
  API only, restart `unless-stopped`, non-root user
  `10001:10001`, read-only root filesystem + `/tmp` tmpfs, no
  host network, no bind-mounted source, healthcheck on
  `/health`. Dev profile (`docker-compose.yml`) unchanged.
  NOT Docker-tested: no Docker CLI on the build VM (YAML parse
  + unit tests only — build/run on the deployment host first).
- **Readiness** (`GET /api/v1/health/ready`): verifies the API
  can reach its store (`store_backend: in-memory` in dev;
  503 while unreachable). Liveness stays `GET /health`.
  App version `0.7.0-phase7`.
- **Security checklist** (`docs/PRODUCTION_CHECKLIST.md`): RLS
  verified live (Phase 1); secrets grep clean; no service-role
  key in the repo; tenant isolation 404-not-403; activity_log
  append-only; approval Mohamed-only; n8n DISABLED; dashboard
  not public. OPEN (owner Mohamed): migrations 003+004
  unapplied, Supabase Auth unwired, prod compose untested in
  Docker, alert thresholds unapproved.
- **Backup/restore** (`infrastructure/deployment/BACKUP_RESTORE.md`):
  export command, 9 core tables + 003/004 additions, restore
  order 001 → 002 → seed → 003 → 004 → data, RLS re-check SQL.
  No backup run in Phase 7.
- **Scaling** (`docs/SCALING.md`): split points already in the
  skeleton (API / Task Engine / Adapters / ACCP / Policy
  Engine); scales first: Task Engine workers, then adapters;
  does NOT scale by adding agents: approvals — one human.
- **Runbook** (`docs/RUNBOOK.md`): start/stop/restart, unpause,
  verify-after-restart, stuck-task recovery, stop-everything.
  Correction recorded there: the design note's
  "BLOCKED → REWORK → reassign" does not exist in the frozen
  10-state machine — the real path is BLOCKED → ASSIGNED →
  claim (or release → READY → reassign, or Mohamed-only cancel).
- **Monitoring** (`infrastructure/monitoring/README.md`): what to
  watch (error rate, lease expiries, blocked-task age, pending
  approvals, heartbeat staleness) + proposed alert thresholds
  for Mohamed to approve.
- **Deliberately NOT in Phase 7:** no deployment to any
  production host, no cloud resource created, no domain bought,
  no money spent; no n8n activation, no dashboard made public,
  no real account linked; no change to governance, approvers, or
  the state machine to make deployment easier. Phase 7 ends at
  "ready to deploy".

## What is deliberately NOT built

- Provider execution / adapters, any real Muse/Hermes/OpenAI account
  — **Phase 3 is mock only**; a real account needs a human decision
  and credentials held outside the repo.
- Any deployment, domain or hosting — **Phase 7 prepares it; nothing
  is deployed**.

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

## Phases 0–7 status

| Phase | Status | Tests |
|---|---|---|
| 0 — Spec (SPEC-1.0) | Frozen | — |
| 1 — Company Core | Implemented, live on GitHub + Supabase (001+002+seed) | count not recorded |
| 2 — Task Engine | Implemented | 63 |
| 3 — Provider Adapters (mock only) | Implemented | 87 |
| 4 — ACCP/1.0 | Implemented | 146 |
| 5 — Policy Engine | Implemented | 176 |
| 6 — Observability (read-only) | Implemented | 189 |
| 7 — Production readiness (no deploy) | Implemented — **ready to deploy, NOT deployed** | 203 |

**What is live vs not:** live = the GitHub repo
(`SeniorMohamed/MAO`, main) and the Supabase project
`ai-company` (migrations 001+002+seed only). NOT live = the API
(local only), the dashboard (local only, served by the API),
the Telegram bot (no polling/webhook), the n8n workflows (all
DISABLED), any production host, domain, or real provider account.
Migrations 003 + 004 are SQL only, unapplied on live Supabase.

## The next gate — human decisions required

Phases 0–7 are complete. **Nothing after Phase 7 runs without
Mohamed's explicit go-ahead.** He reviews everything in the
morning and decides:

1. **Pilot project** — the first real project and which agent
   starts it (still open since Phase 0).
2. **Production scope/hosting** — where the API runs (open
   since Phase 0; Phase 7 prepared the profile, it did not
   choose the host).
3. **n8n activation** — whether to activate the six DISABLED
   notification workflows (n8n UI, his decision).
4. **Supabase Auth wiring** — whether to wire the live Supabase
   project into the API (currently in-memory store + tenant
   header; SQL-only migrations + seeds, applied 2026-12-02).
5. **Migrations 003 + 004** — a human applies them in the
   Supabase SQL Editor and verifies the tables/status.
6. **Level-1 auto-close question (Phase 5)** — whether a
   level-1 task may close without a recorded Mohamed decision
   (currently it still closes through the Phase 2 close path).
7. **Approver** — decided: Mohamed ONLY. Hermes in future acts
   only through Mohamed, never as an approver on its own.
