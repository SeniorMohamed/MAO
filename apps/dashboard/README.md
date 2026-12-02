# Phase 6 — Web Dashboard (read-only)

Implemented in Phase 6. Served by the API app at `/dashboard/`
(`index.html` + `app.js`, static files mounted in
`apps/api/main.py`). Local review only — **not deployed anywhere**.

## What it is

A minimal static front-end over the API. Every view is fed ONLY by
`GET /api/v1/...`:

- **Task board** — tasks grouped by the 10 states
  (`GET /api/v1/tasks`).
- **Agent status** — IDLE / BUSY / UNAVAILABLE + `last_seen_at` +
  heartbeat/lease staleness (`GET /api/v1/health/agents`).
- **Activity feed** — state transitions
  (`GET /api/v1/events/stream`).
- **Approvals** — pending (Mohamed's decision needed) and decided
  (`GET /api/v1/approvals`).

## What it is not

- No direct database access, no Supabase client in the dashboard.
- No writes: `app.js` contains no POST/PUT/PATCH/DELETE call.
  Approvals are decided only via the API by Mohamed (Phase 5);
  the dashboard only shows them.
- No new auth system: the reviewer types the tenant
  (`X-Organization-Id`) into the page. When Supabase Auth exists,
  this page is replaced by token-based access; the API routes do
  not change.
- No public deployment, no domain, no hosting.

## Run

```bash
.venv/bin/uvicorn apps.api.main:app --port 8123
# open http://127.0.0.1:8123/dashboard/
```
