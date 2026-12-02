# API — Phase 1 (built)

FastAPI service, base path `/api/v1` (SPEC-1.0 S4). Local dev only.

Run from repo root with the venv active:

```bash
uvicorn apps.api.main:app --reload --port 8000
```

Health: `GET /health` and `GET /api/v1/health`.

Tenant context: every `/api/v1` call needs an `X-Organization-Id`
header (see `auth.py`). The seeded organization id is
`ea66e488-abf7-5321-85f5-8592bb0464a0` (slug `ai-company`).

Endpoints in Phase 1: organizations, departments, agents
(register/list/get/status/heartbeat), projects (registry only).
No task endpoints — Task Engine is Phase 2.
No provider sessions — agents are mock/inactive (Phase 3).
