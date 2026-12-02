# Backup / Restore — Supabase project `ai-company` (Phase 7)

Project: `ai-company`, ref `ghfykegohoakwrbnvkei`, region
`eu-west-1`. Migrations 001 + 002 + seed applied 2026-12-02.
Migrations 003 + 004 are SQL only, NOT applied.

**No backup is run in Phase 7.** These notes + a tested export
command are the deliverable. A backup is run only by a human,
from a machine that holds the database password — never from a
build step, never with credentials in the repo.

## What to back up

The 9 core tables (migration 001):

- `organizations`, `departments`, `organization_members`,
  `agents`, `projects`, `tasks`, `task_dependencies`,
  `activity_log`, `approvals`

Plus, once migrations 003/004 are applied (human step):

- `task_assignments`, `execution_locks` (003)
- `approvals` gains the `CONSUMED` status + `consumed_at` (004)
  — same table, no extra export needed; verify the status check
  constraint survives the restore.

## Where backups live

**Never in the repo.** Store exports outside version control, on
a machine Mohamed controls (e.g. Narmer), with the date in the
filename (`ai-company-backup-YYYY-MM-DD.dump`). A backup file in
the repo is a data leak and a deployment blocker.

## Export command

Run from a machine with `pg_dump` (PostgreSQL 16 client tools).
`DATABASE_URL` is the Supabase Postgres connection string from
the Supabase dashboard (Settings → Database); it holds the
database password, so it is typed or pasted at the terminal, never
written to a file in the repo and never committed.

```bash
# Full logical backup (schema + data), one file, restorable with pg_restore.
pg_dump --format=custom --no-owner --no-privileges \
  --dbname="$DATABASE_URL" \
  --file="ai-company-backup-$(date +%F).dump"
```

Table-scoped export (the 9 core tables only, e.g. before a
migration rehearsal):

```bash
pg_dump --format=custom --no-owner --no-privileges \
  --dbname="$DATABASE_URL" \
  -t public.organizations -t public.departments \
  -t public.organization_members -t public.agents \
  -t public.projects -t public.tasks \
  -t public.task_dependencies -t public.activity_log \
  -t public.approvals \
  --file="ai-company-tables-$(date +%F).dump"
```

Add `-t public.task_assignments -t public.execution_locks` once
migration 003 is applied.

**Command test status (Phase 7, recorded honestly):** `pg_dump`
16 is installed on the build VM, and the flag/table arguments
were validated against the migration files (the table list above
matches `001_init_core.sql` + `003_task_assignments_locks.sql`
exactly — asserted by `tests/unit/test_production_config.py`).
The command was NOT run against the live Supabase project: no
database password exists in this repo or on this VM, and Phase 7
runs no backup. The first real run is a human step; record its
date and file size here when it happens.

## Restore order

Restore into an empty project (or a fresh schema) in this order:

1. `001_init_core.sql` — tables, constraints, indexes.
2. `002_rls_policies.sql` — RLS + tenant policies.
3. Seed data (the seed organization + AGT-001..AGT-006 registry).
4. `003_task_assignments_locks.sql` — only after 001–002 + seed.
5. `004_policy_consumed_status.sql` — only after 003.
6. Data restore (`pg_restore`) of the backup file.

Never restore data before the schema + RLS exist: a data-first
restore lands rows in tables with no policies.

```bash
# Example data restore (empty target project, DATABASE_URL set as above).
pg_restore --no-owner --no-privileges --dbname="$DATABASE_URL" \
  ai-company-backup-YYYY-MM-DD.dump
```

## RLS re-check after restore

After ANY restore, before the API points at the database:

```sql
-- Every table must have RLS enabled.
select tablename, rowsecurity from pg_tables
where schemaname = 'public' order by tablename;
-- Every table must have its tenant policy (migration 002).
select tablename, policyname from pg_policies
where schemaname = 'public' order by tablename, policyname;
```

If a table shows `rowsecurity = false` or a missing policy, STOP:
re-apply `002_rls_policies.sql` and re-check. An unrestored RLS
policy is a data-exposure incident, not a cosmetic gap.

## Recovery targets (proposed, unapproved)

- Backup cadence: daily once the system is live (proposed).
- Retention: 30 days (proposed).
- Both are Mohamed's decision; nothing is scheduled in Phase 7.
