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
