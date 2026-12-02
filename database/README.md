# Database — Phase 1 (SQL files only, never executed)

- `migrations/001_init_core.sql` — 9 tables: the SPEC-1.0 S5 core 6
  (projects, agents, tasks, task_dependencies, activity_log, approvals)
  plus the registry tables Phase 1 needs (organizations, departments,
  organization_members). Includes the 10 task states, optimistic
  concurrency (`version`), execution lease (`lease_until`), mandatory
  indexes and the activity_log idempotency index.
- `migrations/002_rls_policies.sql` — RLS enabled on all 9 tables,
  tenant isolation on `organization_id`, append-only activity_log
  (SELECT + INSERT only).
- `policies/rls_policies.sql` — same policies as 002, kept as the
  canonical review copy. Keep in sync until Phase 5.
- `seeds/001_seed_registry.sql` — the 6 mock agents + departments +
  seed organization, identical to `core/agent-manager/registry.py`.
  Idempotent (`ON CONFLICT DO NOTHING`).

Nothing here is executed by Phase 1 code, tests or docker-compose.
Execution happens only after a human creates a Supabase project
(see repo README.md, "Next gate").
