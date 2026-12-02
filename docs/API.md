# API — Phase 3 (`/api/v1`)

Base: `http://localhost:8000/api/v1` (SPEC-1.0 S4). JSON only, UTC
ISO-8601 times, UUID storage IDs.

Auth (local dev): `X-Organization-Id` header on every `/api/v1` call.
Missing header → 401 UNAUTHENTICATED. Replaced by Supabase Auth
when a project exists; routers are unaffected.

Error envelope (all errors):
`{"error": {"code", "message", "details"}, "request_id": "REQ-<uuid>"}`.
Validation failures are 400 VALIDATION_ERROR. Cross-tenant access is
404 NOT_FOUND, never 403. Lists return `{"items": [...],
"next_cursor": null}`.

Idempotency: POST writes accept `Idempotency-Key`. Same key + same
body replays the first result; same key + different body → 409
IDEMPOTENCY_CONFLICT.

Endpoints (Phase 1):
- `GET /health`, `GET /api/v1/health`
- Organizations: `POST/GET /api/v1/organizations`, `GET /{id}`
- Departments: `POST/GET /api/v1/departments`, `GET /{id}`
- Agents: `POST/GET /api/v1/agents`, `GET /{id|agent_code}`,
  `GET /{id}/status`, `POST /{id}/heartbeat`
- Projects: `POST/GET /api/v1/projects`, `GET /{id}` (registry only)

Endpoints (Phase 2 — Task Engine, SPEC-1.0 S4):
- Tasks: `POST/GET /api/v1/tasks`, `GET /tasks/queue`,
  `GET/PATCH /tasks/{id}`, `GET /tasks/{id}/events`
- `POST /tasks/{id}/assign` (Orchestrator only, `X-Actor-Role:
  orchestrator`), `/release`, `/claim` and `/heartbeat`
  (`X-Actor-Agent` must be the named owner), `/events`, `/complete`,
  `/review` (QA, `X-Actor-Agent: AGT-006` only)
- `POST /tasks/sweep-stale` (Orchestrator only)
- Approvals: `GET /api/v1/approvals`, `GET /{id}`,
  `POST /{id}/decision` — decided_by must be `mohamed`; any other
  decider is 403 APPROVER_NOT_AUTHORIZED. Hermes is never an approver.
- `GET /api/v1/events/stream`, `GET /api/v1/reports/operations`
  (read-only)

NOT in Phase 2: provider execution / adapters (Phase 3), ACCP
transport (Phase 4), Policy Engine (Phase 5), dashboard/Telegram/n8n
(Phase 6).

Endpoints (Phase 3 — Provider Adapters, mock only):
- `GET /api/v1/adapters`, `GET /api/v1/adapters/{name}` — read-only
  list / one adapter with capabilities; unknown name → 400
  UNKNOWN_PROVIDER. There is NO execute endpoint here.
- `POST /api/v1/tasks/{id}/execute` (`X-Actor-Agent` must be the
  named owner; task must be IN_PROGRESS, inside the lease) — runs
  the owner's provider adapter (default: the agent's recorded
  provider; another provider only when it equals the task's
  `fallback_provider`, Orchestrator-set). Returns the adapter result
  (`status` ok|blocked, `output_ref`, `summary`, `evidence`,
  `duration_ms`, `attempt`, `task_status`). A blocked outcome
  (capability mismatch / timeout) is 200 with status "blocked" and
  the task already BLOCKED with a recorded event. Adapter output is
  evidence, not a state change: the task stays IN_PROGRESS until the
  owner submits (`/complete` → IN_QA_REVIEW, QA still gates).
- Tasks carry `fallback_provider` (create/patch; must name a
  registered adapter, otherwise 400 UNKNOWN_PROVIDER).

Endpoints (Phase 5 — Governance & Policy Engine):
- Every mutating endpoint runs the Policy Engine first
  (deny-by-default over the SPEC-1.0 S3 matrix; sensitive
  operations — publish, delete, pay, activate, deploy, change
  secrets/permissions — denied for every agent, 403 + audit row).
  AGT-001 proposes/drafts and never executes; AGT-006 reviews
  and never executes or closes.
- Approvals: `POST /api/v1/approvals` (Orchestrator / AGT-001 /
  Mohamed; PENDING, 24h default expiry), `POST
  /approvals/{id}/decision` and alias `POST /approvals/{id}/decide`
  (decided_by must be `mohamed`), `GET /api/v1/approvals`
  (+ `?task_id=` filter). Execution approvals are consumed once
  (reuse → 403 APPROVAL_ALREADY_USED); close approvals are
  single-use by decision (reuse → 409, expired → 422).
- Governance: `POST /tasks/{id}/claim` accepts `approval_id`;
  level 2/3 tasks need a recorded Mohamed execution approval
  before the claim (level 3 also needs `qa_verdict: APPROVED` on
  it); rework resume needs a fresh one (`payload.approval_id`).
  `PATCH /tasks/{id}` may raise `governance_level`, never lower
  it (403). A level 3 task cannot reach DONE without a recorded
  Mohamed decision.
- Audit: `GET /api/v1/audit/policy` (filters: decision, actor,
  action, task_id); `GET /api/v1/events/stream?event_type=
  POLICY_DENY` (or POLICY_ALLOW). State-history endpoints exclude
  POLICY_* rows by default.

Endpoints (Phase 6 — Observability, read-only):
- `GET /api/v1/health/agents` — the one status source for the
  dashboard and n8n: per-agent operational status (IDLE / BUSY /
  UNAVAILABLE), `last_seen_at`, `heartbeat_stale` (stale after
  2 × 60s without a heartbeat), `stale_lease_count`, plus
  `stale_leases` (IN_PROGRESS tasks past their 15-minute lease),
  `lease_minutes: 15`, `heartbeat_interval_seconds: 60`.
  Tenant-scoped, read-only.
- Dashboard: `GET /dashboard/` (static front-end) + `GET
  /dashboard/app.js`, served by the API app. Fed ONLY by GET
  `/api/v1/...` (tasks, agents, activity, approvals, health).
  No writes: the dashboard serves GET/HEAD only (other methods
  are 405). Local review only, not deployed anywhere.
- Telegram (`apps/telegram-bot/`): notification payloads only —
  task assigned / blocked, QA verdict, approval requested /
  decided, task DONE — plain text, no approval buttons. Token
  from the environment only; payloads containing secret-shaped
  content are refused. No polling/webhook yet (Phase 7).
- n8n (`automation/n8n/`): six exported workflows, one per event,
  Webhook in → Telegram message out, all exported DISABLED
  (`active: false`). Never activated in Phase 6, never by code.
