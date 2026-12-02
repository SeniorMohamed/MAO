# Deployment — Phase 1: local only

- Local: venv + `uvicorn apps.api.main:app --reload --port 8000`
  from the repo root. See repo README.md.
- `docker-compose.yml` (repo root) runs the API only, on port 8000,
  from the local source tree. No database service is defined in
  Phase 1 — there is no Supabase project and no Postgres to run
  against yet. A Postgres service is added when the Supabase
  project exists and migrations are first applied.
- No production deployment exists. No domain, no hosting, no CI.
  Those are Phase 6 decisions, made by a human.

## Phase 7: production readiness (no deploy)

Phase 7 prepares deployment; it does not deploy. The production
profile is `docker-compose.prod.yml` (repo root): API only,
restart `unless-stopped`, non-root user `10001:10001`, read-only
root filesystem with a `/tmp` tmpfs, healthcheck on `/health`,
no host network, no bind-mounted source. The dev profile in
`docker-compose.yml` is unchanged.

- Health: `GET /health` (liveness) and `GET /api/v1/health/ready`
  (readiness — the API can reach its store; 503 while it cannot).
- Runbook: `docs/RUNBOOK.md` (start/stop/restart, unpause,
  verify-after-restart, stuck-task recovery, stop-everything).
- Security checklist: `docs/PRODUCTION_CHECKLIST.md`.
- Backup/restore: `infrastructure/deployment/BACKUP_RESTORE.md`.
- Scaling: `docs/SCALING.md`. Monitoring:
  `infrastructure/monitoring/README.md`.

Docker test status (recorded honestly): the `docker` CLI is not
installed on the build VM, so the prod profile was validated by
YAML parse + unit tests only — it was NOT built or run. Build and
run it on the deployment host before the first deploy.

Deployment itself is a separate step AFTER Mohamed's morning
review. No host, domain, cloud resource or money exists yet.
