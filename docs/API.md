# API — Phase 2 (`/api/v1`)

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
