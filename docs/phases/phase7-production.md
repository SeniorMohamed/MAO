# Phase 7 — Production Deployment — Design Note

Status: IMPLEMENTED 2026-12-02 (see "Implemented" below).
Written while Phase 2 is being built in the same repo.
Do not implement until Phase 6 is pushed and green. — Done:
Phase 6 was at 1b3c2b4, green (189 pytest), before this build
started.

## Source of truth
- `docs/DEPLOYMENT.md` (Phase 1: local only), `docker-compose.yml`
  (API only, port 8000), `infrastructure/docker/Dockerfile.api`,
  `infrastructure/deployment/README.md`, `infrastructure/monitoring/README.md`.
- Open decisions from Phase 0: production scope/hosting is decided
  by Mohamed BEFORE Phase 6/7 deployment — it is still open at the
  time of writing. Phase 7 therefore prepares deployment, it does
  NOT choose the host for him.

## What Phase 7 builds (in order)
1. Production docker-compose profile: `docker-compose.prod.yml`
   (API service, healthcheck on `/health`, restart policy,
   non-root user, read-only root filesystem where possible, no
   host-network). Local `docker-compose.yml` stays the dev profile.
   Compose is NOT docker-tested against a live host in Phase 7
   unless a local Docker is available; record the test result
   honestly either way.
2. Health checks + readiness: `/health` (liveness) and a readiness
   check that verifies the API can reach its store (in-memory in
   dev; Supabase when wired). Uptime/monitoring notes in
   `infrastructure/monitoring/` — what to watch (error rate,
   lease expiries, blocked-task age, pending approvals) and the
   alert thresholds proposed for Mohamed to approve.
3. Backup/restore notes: Supabase project `ai-company`
   (`ghfykegohoakwrbnvkei`, eu-west-1) — how to export the 9 tables,
   where backups live (never in the repo), restore order
   (001 → 002 → seed), and the RLS re-check after restore.
   No backup is run in Phase 7; the notes + a tested export command
   are the deliverable.
4. Security checklist (`docs/PRODUCTION_CHECKLIST.md`): RLS enabled
   on all tables (verified in Phase 1 live); secrets via env only
   (`.env.example` placeholders, secrets grep clean before push);
   no service-role key in the repo; tenant isolation 404-not-403;
   activity_log append-only; approval = Mohamed only; n8n workflows
   stay DISABLED until he activates them; dashboard not public.
   Every item is checked or marked open with an owner (Mohamed).
5. Scaling notes: modular monolith → split points already in the
   skeleton (API / Task Engine / Adapters / ACCP / Policy Engine);
   agent identity independent of provider (ADR-04); what scales
   first (Task Engine workers, then adapters) and what does NOT
   scale by adding agents (approvals — one human).
6. Runbook (`docs/RUNBOOK.md`): start/stop/restart, unpause
   procedure, how to verify after a restart (`/health`, agents
   list, one READY task claimed by its mock owner), how to recover
   a stuck task (BLOCKED → REWORK → reassign, by Mohamed's decision),
   and the "stop everything" procedure. Deployment itself is a
   separate step AFTER Mohamed's morning review — Phase 7 ends at
   "ready to deploy", not "deployed".

## Deliberately NOT in Phase 7
- NO deployment to any production host, NO cloud resource created,
  NO domain bought, NO money spent.
- NO n8n activation, NO dashboard made public, NO real account linked.
- NO change to governance, approvers, or the state machine to make
  deployment easier.

## Tests (must pass before push)
- `tests/unit/test_production_config.py`: prod compose file parses,
  no secrets/credentials in any compose/Dockerfile/env example,
  healthcheck path exists, restart policy set.
- `tests/integration/test_runbook_smoke.py`: the runbook's verify
  commands (health + agents + task flow) pass against the local API.
- Repo-wide secrets grep clean (`grep -ri` for key/token/secret/
  password across non-`.git` files, excluding `.env.example`
  placeholders and docs that name the concept).

## Implemented (2026-12-02, Phase 7)

1. **Prod compose** (`docker-compose.prod.yml`): API only,
   restart `unless-stopped`, user `10001:10001` (non-root),
   `read_only: true` + `/tmp` tmpfs, no host network, no
   bind-mounted source, healthcheck on `/health` (python
   urllib, 30s interval / 5s timeout / 3 retries / 10s start
   period). Dev profile `docker-compose.yml` unchanged.
   Docker test status: NOT Docker-tested — the `docker` CLI is
   not installed on the build VM. Validated by YAML parse +
   unit tests only; build/run on the deployment host first.
2. **Readiness** (`GET /api/v1/health/ready`, `apps/api/routers/
   health.py`): `{"status": "ready", "store_backend":
   "in-memory", "store_reachable": true, ...}`; 503 while the
   store is unreachable. No tenant header (load balancers call
   it unauthenticated). App version bumped to `0.7.0-phase7`.
3. **Backup/restore** (`infrastructure/deployment/BACKUP_RESTORE.md`):
   9 core tables + `task_assignments`/`execution_locks` (003)
   + `CONSUMED` (004); restore order 001 → 002 → seed → 003 →
   004 → data; RLS re-check SQL. No backup run in Phase 7.
   Export command validated as far as possible without live
   credentials: `pg_dump` 16 accepts the flags/table list
   (fails only at connection to the dummy host); the table list
   is asserted against the migrations by
   `tests/unit/test_production_config.py`.
4. **Security checklist** (`docs/PRODUCTION_CHECKLIST.md`):
   RLS verified live (Phase 1); secrets grep clean; no
   service-role key in the repo; tenant isolation 404-not-403;
   activity_log append-only; approval Mohamed-only; n8n
   DISABLED; dashboard not public. OPEN items (owner Mohamed):
   migrations 003+004 unapplied, Supabase Auth unwired,
   prod compose untested in Docker, alert thresholds unapproved.
5. **Scaling** (`docs/SCALING.md`): split points (API / Task
   Engine / Adapters / ACCP / Policy Engine); scales first:
   Task Engine workers, then adapters; does NOT scale by adding
   agents: approvals — one human.
6. **Runbook** (`docs/RUNBOOK.md`): start/stop/restart, unpause,
   verify-after-restart, stuck-task recovery, stop-everything.
   **Correction to this design note:** the note said
   "BLOCKED → REWORK → reassign". That path does NOT exist in
   the frozen 10-state machine (REWORK comes only from
   IN_QA_REVIEW / AWAITING_APPROVAL). The runbook uses the real
   path: BLOCKED → TASK_UNBLOCKED → ASSIGNED → claim →
   IN_PROGRESS, or release → READY → reassign, or Mohamed-only
   cancel. The state machine was NOT changed to fit the note.
7. **Monitoring** (`infrastructure/monitoring/README.md`):
   what to watch (error rate, lease expiries, blocked-task age,
   pending approvals, heartbeat staleness) + proposed alert
   thresholds for Mohamed to approve (nothing alerts until he
   does).

Tests: **203 passed, 0 failed** (189 baseline + 14 new: 10
production-config, 4 runbook smoke). Uvicorn smoke test on port
8123: `/health` 200 (version `0.7.0-phase7`),
`/api/v1/health/ready` 200 (`ready`, in-memory, 6 agents),
`/api/v1/health/agents` 200 (6 agents, all heartbeat-stale
before any heartbeat, as seeded), `/dashboard/` 200.
Secrets grep clean before push (only hit: a `<redacted>` test
fixture; webhook paths and the public Supabase project ref are
not credentials).

Deliberately NOT done (as designed): no deployment to any
production host, no cloud resource created, no domain bought,
no money spent; no n8n activation, no dashboard made public,
no real account linked; no change to governance, approvers, or
the state machine. Migrations 003 + 004 NOT executed (SQL only,
live Supabase untouched).

## Gate — end of Phases 0–7
Full pytest green, commit "Phase 7: Production readiness (no deploy)",
pushed to origin main, SHA verified via `git ls-remote origin HEAD`.
Then STOP: hand the whole repo + this checklist to Mohamed for
morning review. Nothing after Phase 7 runs without his explicit
go-ahead.
