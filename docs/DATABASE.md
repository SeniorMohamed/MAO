# Database — Phase 2

PostgreSQL via Supabase (SPEC-1.0 S5). Live project `ai-company`
(ref `ghfykegohoakwrbnvkei`, eu-west-1) holds the Phase 1 core;
**migration 003 is SQL only and has NOT been executed against it.**
A human applies it in the SQL Editor after Phase 2 is accepted.

- Core 9 tables (Phase 1, live): `organizations`, `departments`,
  `organization_members`, `agents`, `projects`, `tasks`,
  `task_dependencies`, `activity_log`, `approvals`.
- Phase 2 tables (003, SQL only): `task_assignments` (one ACTIVE
  assignment per task, score + recorded reason) and
  `execution_locks` (atomic claim lock, 15-minute lease). Both are
  pulled forward from SPEC-1.0 S5 degree 3; the `tasks` table is
  unchanged (same columns, same 10 states).

- Core 6 tables: `projects`, `agents`, `tasks`, `task_dependencies`,
  `activity_log`, `approvals` — see `database/migrations/001_init_core.sql`.
- Registry tables: `organizations`, `departments`, `organization_members`.
- Task states (only these 10): NEW, READY, ASSIGNED, IN_PROGRESS,
  BLOCKED, IN_QA_REVIEW, AWAITING_APPROVAL, REWORK, DONE, CANCELLED.
- RLS enabled on all 9 tables (`002_rls_policies.sql`); tenant
  isolation on `organization_id`; `activity_log` append-only
  (SELECT + INSERT only); idempotency via unique partial index on
  `(organization_id, idempotency_key)`.
- `task_dependencies` has no `organization_id`: isolation is enforced
  by the API verifying both tasks belong to the tenant (Phase 2), and
  by the RLS policy checking both referenced tasks.
- Seeds (`database/seeds/001_seed_registry.sql`) match
  `core/agent-manager/registry.py` exactly — same UUIDs, same
  capabilities/permissions, status IDLE, no sessions or secrets.

Growth degrees (same tables, no migration of truth): degree 2 adds
agent_sessions, messages, artifacts, notifications, knowledge_items
(Phase 4–5); degree 3 adds agent_skills, agent_providers,
task_assignments, policies, audit_logs, usage_records, outbox_events,
execution_locks (Phase 7).
