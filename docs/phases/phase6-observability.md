# Phase 6 — Observability — Design Note

Status: IMPLEMENTED 2026-12-02 (see "Implemented" below).
Written while Phase 2 was being built in the same repo.
Do not implement until Phase 5 is pushed and green. — Done:
Phase 5 was at cba9282, green, before this build started.

## Source of truth
- SPEC-1.0 ADR-06: interfaces are Web Dashboard + Telegram, one
  source of truth (Supabase via the API). ADR-08: n8n is a
  notification/automation worker only, never a decision-maker.
- Placeholders: `apps/dashboard/README.md`, `apps/telegram-bot/README.md`,
  `automation/n8n/README.md`, `infrastructure/monitoring/README.md`.
- Unified design: monitoring = Supabase (source of truth) + dashboard
  + Telegram group "EVYNDRA | AI COMPANY OPERATIONS" + n8n
  notifications only.

## What Phase 6 builds (in order)
1. Dashboard (read-only first): `apps/dashboard/` — pages fed ONLY
   by `GET /api/v1/...` (tasks, agents, activity log, approvals).
   No direct DB access from the dashboard, no writes except through
   the API with the tenant header. Views: task board by state (the
   10 states), agent status (IDLE/BUSY/UNAVAILABLE + last_seen_at),
   activity feed, approvals pending/decided. Keep it server-rendered
   or a minimal static front-end over the API — no new auth system;
   the dashboard is for Mohamed's review, not a public site.
   Do NOT deploy publicly in Phase 6.
2. Telegram bot skeleton: `apps/telegram-bot/` — notifications ONLY:
   task assigned, task blocked, QA verdict, approval requested,
   approval decided, task DONE. One-way out (API → Telegram) plus
   read-only status queries. NO command that executes a task, changes
   state, or approves anything — approval happens only via the API
   by Mohamed (Phase 5). Bot token is a secret: placeholder in
   `.env.example` only, never in the repo, never in a test.
3. n8n workflow JSON exports: `automation/n8n/` — notification
   workflows as exported JSON (webhook in → Telegram message out),
   one per event type above. ALL workflows exported DISABLED
   (`active: false`) and documented as such. They are never activated
   in Phase 6, and never activated by code — activation is a human
   decision by Mohamed, in the n8n UI, after morning review.
4. Health/readiness endpoints: `GET /health` (exists, Phase 1) +
   `GET /api/v1/health/agents` (registry status + lease staleness)
   so the dashboard and n8n have one status source.

## Deliberately NOT in Phase 6
- No public deployment, no domain, no hosting purchase.
- No n8n activation, no workflow that writes state, no n8n
  decision-making.
- No Telegram approval buttons, no "tap to approve" — approval is
  a recorded API decision by Mohamed (Phase 5), Telegram only
  notifies.
- No new user accounts or roles in the dashboard.

## Tests (must pass before push)
- `tests/integration/test_dashboard_api.py`: dashboard read
  endpoints return tasks/agents/activity/approvals for the tenant
  and 404 cross-tenant; no dashboard endpoint writes state.
- `tests/unit/test_notifications.py`: notification payloads for
  each event type are correct and contain no secrets; Telegram
  payload builder rejects a payload containing a token/key.
- n8n JSON validity: every file under `automation/n8n/` parses as
  JSON, has `active: false`, and references only the notification
  webhook + Telegram node (no DB-write, no HTTP-to-API-mutation node).

## Implemented (2026-12-02)

All four items built, in order, exactly as designed — plus the
tests and gate below. Base: Phase 5 at cba9282, local tree clean.

1. **Dashboard** (`apps/dashboard/index.html` + `app.js`, served
   at `/dashboard/` by a StaticFiles mount in `apps/api/main.py`):
   task board by the 10 states, agent status (IDLE/BUSY/
   UNAVAILABLE + last_seen_at), activity feed, approvals
   pending/decided. Fed ONLY by GET `/api/v1/...`. No direct DB
   access, no writes (StaticFiles serves GET/HEAD only;
   POST /dashboard/ is 405, pinned by test). No new auth system;
   the reviewer types the tenant id. NOT deployed publicly.
2. **Telegram bot skeleton** (`apps/telegram-bot/notifications.py`,
   `bot.py`, `.env.example`): `build_notification` for the six
   event types (task_assigned, task_blocked, qa_verdict,
   approval_requested, approval_decided, task_done) — plain text,
   no inline keyboards, no approval buttons. The builder raises
   ValueError on any secret-shaped content (bot token, API key,
   labelled password). `bot.py` adds `send_message` (token from
   `TELEGRAM_BOT_TOKEN` env only) and read-only status replies
   (`/status`, `/tasks`, `/approvals`, `/help`) built from GET
   endpoints only. No polling loop, no webhook — wiring to
   Telegram updates is a Phase 7 decision.
3. **n8n workflows** (`automation/n8n/notify-*.json`, six files):
   Webhook in → Telegram message out, one per event type,
   webhook paths `ai-company/<event>`. ALL exported DISABLED
   (`"active": false`). Telegram credential is a placeholder
   (`id: null`) to configure in the n8n UI. NEVER activated in
   Phase 6, never by code — activation is Mohamed's decision in
   the n8n UI after morning review.
4. **Health endpoint** (`apps/api/routers/health.py`):
   `GET /api/v1/health/agents` — per-agent status + last_seen_at
   + `heartbeat_stale` (stale after 2 × 60s = 120s) + stale
   15-minute leases on IN_PROGRESS tasks. Actual values used:
   `lease_minutes: 15`, `heartbeat_interval_seconds: 60`,
   `heartbeat_stale_after_seconds: 120`. Tenant-scoped, read-only.

Actual values: app version `0.6.0-phase6`. Tests: 189 passed,
0 failed (176 baseline + 13 new: 5 dashboard, 4 notifications,
4 n8n). Uvicorn smoke test on port 8123: `/health` 200,
`/api/v1/health/agents` 200 (6 agents, all heartbeat-stale
before any heartbeat, as seeded), `/dashboard/` 200 HTML,
`/dashboard/app.js` 200, POST `/dashboard/` 405.

Deliberately NOT done (as designed): no public deployment, no
domain, no hosting purchase; no n8n activation, no workflow that
writes state, no n8n decision-making; no Telegram approval
buttons; no new user accounts or roles. Migrations 003 + 004
were NOT executed (SQL only, live Supabase untouched).

## Gate to Phase 7
Full pytest green, commit "Phase 6: Observability (read-only)",
pushed to origin main, SHA verified via `git ls-remote origin HEAD`.
