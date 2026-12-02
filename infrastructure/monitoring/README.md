# Phase 6 — Monitoring

Implemented in Phase 6 (read-only).

## Status sources

- `GET /health` and `GET /api/v1/health` — service up (Phase 1).
- `GET /api/v1/health/agents` (Phase 6, `apps/api/routers/health.py`)
  — the one status source for the dashboard and n8n: per-agent
  operational status (IDLE / BUSY / UNAVAILABLE), `last_seen_at`,
  heartbeat staleness (stale after 2 × 60s without a heartbeat),
  and stale 15-minute leases on IN_PROGRESS tasks. Tenant-scoped,
  read-only, no secrets.
- `GET /api/v1/reports/operations` — task counts by state,
  per-agent load, blocked tasks, pending approvals (Phase 2).

## What lives here

This directory holds monitoring notes and runbooks only. There is
no separate metrics server in Phase 6: the dashboard
(`apps/dashboard/`, fed by the GET endpoints above) and the
Telegram notifications (`apps/telegram-bot/`, `automation/n8n/`)
are the observability surface. Metrics export, alerting rules,
and any public status page are Phase 7 decisions, after Mohamed
reviews Phase 6.
