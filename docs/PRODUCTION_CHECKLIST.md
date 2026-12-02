# Production Checklist — AI Company (Phase 7)

Every item is either CHECKED (verified in this repo / on the live
project) or OPEN with an owner. An OPEN item blocks deployment
until Mohamed decides it — nothing here is waived by a build step.

Owner for every OPEN item: **Mohamed**. Approver for every
sensitive operation: **Mohamed ONLY** (Hermes never approves).

## Secrets

- [x] **Secrets via env only.** No key, token or password is in
  the repo. `.env.example` holds placeholders only
  (`YOUR-PROJECT-REF`, `YOUR-ANON-KEY-HERE`). Verified by the
  repo-wide secrets grep before every push (see below).
- [x] **No service-role key in the repo.** The Supabase
  service-role key is never placed in `.env.example`, any compose
  file, any Dockerfile, or any doc. It is passed at deploy time
  as an environment variable by the operator, if it is ever
  needed at all (the API does not need it today).
- [x] **`.env` is git-ignored.** `.gitignore` lists `.env`.
  A real `.env` file must never be committed.
- [x] **Secrets grep clean before push.** Run before every push
  (repo root, excluding `.git`, `.venv`, and the `.env.example`
  placeholders):
  `grep -rInE '(sk-[A-Za-z0-9]{8,}|api[_-]?key|password|secret|token)[[:space:]]*[:=][[:space:]]*["'\''][A-Za-z0-9]' .`
  then eyeball the hits: placeholder text and docs that name the
  concept are fine; a real-looking value is a blocker.
  Phase 7 grep: clean (recorded in the phase note).

## Database / RLS

- [x] **RLS enabled on all tables** — verified live in Phase 1
  against Supabase project `ai-company`
  (`ghfykegohoakwrbnvkei`, eu-west-1). Migrations 001 (core
  tables) + 002 (RLS policies) + seed applied 2026-12-02.
- [ ] **OPEN — Migrations 003 + 004 not applied on live DB.**
  `003_task_assignments_locks.sql` (`task_assignments`,
  `execution_locks`) and `004_policy_consumed_status.sql`
  (`CONSUMED` approval status + `consumed_at`) are SQL only.
  A human applies them in the Supabase SQL Editor and verifies
  the tables/status. Do NOT apply them from a build step.
  After applying, re-run the RLS check: every table must still
  have RLS enabled with its tenant policy (see
  `infrastructure/deployment/BACKUP_RESTORE.md`, restore order).
- [ ] **OPEN — Supabase Auth wiring.** The API still uses the
  in-memory store + `X-Organization-Id` tenant header. Wiring
  the live Supabase project into the API is a later human
  decision, NOT Phase 7. Until it lands, the API must not be
  exposed beyond localhost.

## Tenant isolation / audit

- [x] **Tenant isolation 404-not-403.** Cross-tenant access
  returns 404 (NOT_FOUND), never 403, so existence is never
  leaked. Covered by `tests/security/test_tenant_isolation.py`.
- [x] **activity_log append-only.** Every state transition and
  every policy decision (allow AND deny) is one row; no endpoint
  deletes or edits log rows.
- [x] **Approval = Mohamed only.** `decided_by` must be
  `mohamed`; approvals are single-use, scoped to one
  action/resource, expire after 24h (max 168h). No second
  approver, no approver group, no delegation to Hermes or any
  agent. Covered by the Phase 5 tests.

## Integrations

- [x] **n8n workflows stay DISABLED.** All six workflows in
  `automation/n8n/` export `active: false`. Activation happens
  only in the n8n UI, only by Mohamed, after morning review.
  No code path activates them.
- [x] **Telegram bot sends notifications only.** No polling loop,
  no webhook, no approval buttons. Token from the environment
  only (placeholder in `.env.example`).
- [x] **Dashboard not public.** Served at `/dashboard/` by the
  API process itself (read-only, GET/HEAD only). It is reachable
  only where the API is reachable; there is no separate public
  deployment. Making it public is a deployment decision for
  Mohamed, not a build step.

## Deployment hardening

- [x] **Prod compose profile exists** (`docker-compose.prod.yml`):
  restart `unless-stopped`, non-root user `10001:10001`,
  read-only root filesystem + `/tmp` tmpfs, no host network,
  no bind-mounted source, healthcheck on `/health`.
- [ ] **OPEN — Prod compose not Docker-tested.** The `docker`
  CLI is not installed on the build VM, so the profile was
  validated by YAML parse + unit tests only. Build and run it
  on the deployment host before the first deploy and record the
  result in the runbook's deploy log.
- [x] **Readiness endpoint exists** (`GET /api/v1/health/ready`):
  verifies the API can reach its store; 503 while it cannot.
  In dev the store is in-memory; when Supabase wiring lands,
  this check must query the live database instead.
- [x] **Runbook written** (`docs/RUNBOOK.md`): start/stop/
  restart, unpause, verify-after-restart, stuck-task recovery,
  stop-everything. The stuck-task path follows the frozen
  10-state machine (BLOCKED → ASSIGNED → claim), not the
  design note's BLOCKED → REWORK shortcut, which does not exist.
- [x] **Backup/restore notes written**
  (`infrastructure/deployment/BACKUP_RESTORE.md`): export
  command, table list, restore order, RLS re-check. No backup
  was run in Phase 7.
- [x] **Monitoring notes written**
  (`infrastructure/monitoring/README.md`): what to watch +
  proposed alert thresholds for Mohamed to approve.
- [ ] **OPEN — Alert thresholds unapproved.** The thresholds in
  the monitoring notes are PROPOSED only. Nothing alerts anyone
  until Mohamed approves them and a human wires an alerter.

## What is NOT deployed (deliberately)

- No production host, no cloud resource, no domain, no money spent.
- No dashboard made public, no n8n activation, no real account linked.
- No change to governance, approvers, or the state machine to make
  deployment easier.

Phase 7 ends at "ready to deploy". Deployment itself is a separate
step AFTER Mohamed's morning review.
