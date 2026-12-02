# Phase 6 — Observability — Design Note

Status: DESIGN ONLY. Written while Phase 2 is being built in the same repo.
Do not implement until Phase 5 is pushed and green.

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

## Gate to Phase 7
Full pytest green, commit "Phase 6: Observability (read-only)",
pushed to origin main, SHA verified via `git ls-remote origin HEAD`.
