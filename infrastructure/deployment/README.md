# Deployment (Phase 7 — ready, not deployed)

Phase 7 ends at **"ready to deploy"**. No deployment exists yet:
no host, no domain, no cloud resource, no money spent. Deployment
itself is a separate step AFTER Mohamed's morning review.

## What Phase 7 prepared

- Production compose profile: `docker-compose.prod.yml` (repo
  root) — API only, restart `unless-stopped`, non-root user,
  read-only root filesystem, healthcheck on `/health`, no host
  network, no bind-mounted source. The dev profile stays in
  `docker-compose.yml`.
- Readiness endpoint: `GET /api/v1/health/ready` (store
  reachable; 503 while it is not).
- Security checklist: `docs/PRODUCTION_CHECKLIST.md` — every item
  checked or OPEN with Mohamed as owner.
- Runbook: `docs/RUNBOOK.md` — start/stop/restart, unpause,
  verify-after-restart, stuck-task recovery, stop-everything.
- Backup/restore notes: `infrastructure/deployment/BACKUP_RESTORE.md`
  — export command, table list, restore order, RLS re-check.
  No backup was run in Phase 7.
- Scaling notes: `docs/SCALING.md` — split points, what scales
  first, what does not scale (approvals — one human).
- Monitoring notes: `infrastructure/monitoring/README.md` — what
  to watch + proposed alert thresholds for Mohamed to approve.

## Deploy steps (for AFTER the morning review)

1. Mohamed picks the host/scope (open decision since Phase 0).
2. On the deployment host: build and run the prod profile and
   record the result (the profile was NOT Docker-tested in
   Phase 7 — no Docker CLI on the build VM).
3. Run the runbook verify sequence (`docs/RUNBOOK.md` §4).
4. Apply migrations 003 + 004 in the Supabase SQL Editor (human
   step) and re-run the RLS check.
5. Only then, if Mohamed decides: activate n8n workflows (n8n
   UI), make the dashboard public, link real accounts.

## Deliberately NOT done in Phase 7

No deployment to any production host, no cloud resource created,
no domain bought, no money spent. No n8n activation, no dashboard
made public, no real account linked. No change to governance,
approvers, or the state machine to make deployment easier.
