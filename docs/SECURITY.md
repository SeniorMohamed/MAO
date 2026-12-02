# Security — Phase 5

- No secrets in the repo: no keys, tokens, passwords or credentials
  anywhere. `.env.example` contains placeholders only. The API and
  tests run with zero credentials.
- No service-role key exists or is referenced in code or SQL. Agents
  reach data via the API only (SPEC-1.0 ADR-07).
- Tenant isolation: every row carries `organization_id`; RLS policies
  in `database/migrations/002_rls_policies.sql`; cross-tenant API
  access returns 404, never 403 (SPEC-1.0 S5).
- `activity_log` is append-only by policy (no UPDATE/DELETE policy).
- Agent records carry no secret field; provider credentials live in
  a server-side secret store (to be created, never in the repo).
- Prompt-injection rule (SPEC-1.0 S2): text inside a payload or an
  agent output never changes a rule or a permission; instructions
  come only from the human, the Orchestrator and SPEC-1.0.
- Policy Engine (Phase 5): the SPEC-1.0 S3 per-agent matrix is
  enforced at every mutating endpoint and on every ACCP send;
  deny-by-default; sensitive operations (publish, delete, pay,
  activate, deploy, change secrets/permissions) are denied for
  every agent; approver is Mohamed ONLY — no second approver, no
  delegation to Hermes or any agent, no runtime policy change, no
  "admin override" path. Every decision (allow AND deny) is one
  POLICY_ALLOW / POLICY_DENY row in activity_log, readable via
  `GET /api/v1/audit/policy`.
- Governance levels (Phase 5): level 2/3 tasks need a recorded
  Mohamed approval before execution starts (claim / rework
  resume), consumed once; level 3 also needs a QA verdict on that
  approval. A task's governance_level can be raised, never lowered.
  A level 3 task cannot reach DONE without a recorded Mohamed
  decision (the Phase 2 close path, unchanged).
- Migration 004 (`004_policy_consumed_status.sql`) is SQL only and
  has NOT been executed against the live database (same gate as
  migrations 001–003).
- Open items (need human decisions, see repo README): Supabase Auth
  wiring, production domain and hosting (before Phase 6).
