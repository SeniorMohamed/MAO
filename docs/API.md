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
