# Database — Phase 1

PostgreSQL via Supabase (SPEC-1.0 S5). **SQL files only in Phase 1 —
nothing is executed, no Supabase project exists.**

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
