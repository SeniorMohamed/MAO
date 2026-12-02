# API — Phase 1 (`/api/v1`)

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

NOT in Phase 1: any `/tasks` endpoint (Phase 2), assignment/claim/
complete/review/approval endpoints (Phase 2/5), `/events/stream`
and `/reports/operations` (Phase 2/6).
