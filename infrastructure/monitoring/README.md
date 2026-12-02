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

## Phase 7 — what to watch (monitoring notes)

Status sources (same as above, plus the Phase 7 readiness
endpoint):

- `GET /health` — liveness (process answers).
- `GET /api/v1/health/ready` — readiness (API can reach its
  store; 503 while it cannot). In dev the store is in-memory;
  when Supabase wiring lands this must query the live database.
- `GET /api/v1/health/agents` — per-agent status, heartbeat
  staleness, stale 15-minute leases.
- `GET /api/v1/reports/operations` — task counts by state,
  per-agent load, blocked tasks, pending approvals.

### What to watch

| Signal | Source | Why it matters |
|---|---|---|
| API error rate (5xx share of `/api/v1` calls) | API logs / reverse proxy | A rising 5xx rate is the first sign of a bad deploy or a broken store connection. |
| Readiness flapping (`/api/v1/health/ready` returning 503) | Healthcheck / operator | The store is unreachable; no traffic should be sent. |
| Lease expiries per day | `stale_lease_count` in `/api/v1/health/agents`; sweep results | Agents dying mid-task or heartbeats not arriving. A spike means the agents (or the sweep) are behind. |
| Blocked-task age (oldest BLOCKED task) | `/api/v1/reports/operations` | A task blocked for days is a decision waiting on a human, not a queue problem. |
| Pending approvals + oldest pending approval age | `/api/v1/reports/operations`, `GET /api/v1/approvals` | The one-human bottleneck. Approvals are Mohamed-only; age grows when he is away, and nothing may auto-approve. |
| Heartbeat-stale agents | `/api/v1/health/agents` (`stale_agents`) | An agent silent > 120s (2 missed 60s beats) is treated as UNAVAILABLE; its tasks go BLOCKED. |

### Proposed alert thresholds (PROPOSED ONLY — Mohamed approves)

Nothing alerts anyone until Mohamed approves these and a human
wires an alerter (no alerter exists in Phase 7).

| Alert | Threshold (proposed) | Severity |
|---|---|---|
| API 5xx rate | > 1% over 5 minutes | Page Mohamed |
| Readiness 503 | 3 consecutive checks | Page Mohamed |
| Stale leases | > 5 in one hour | Warn |
| Oldest BLOCKED task | > 24 hours | Warn (decision needed) |
| Oldest pending approval | > 24 hours | Warn (decision needed) |
| Heartbeat-stale agents | any agent stale > 10 minutes | Warn |

These numbers are starting points, not measurements: the system
has no production traffic yet, so no baseline exists. Revisit
them after the first week live.
