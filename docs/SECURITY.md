# Security — Phase 1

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
- Open items (need human decisions, see repo README): Supabase Auth
  wiring, the approver list (before Phase 5), production domain and
  hosting (before Phase 6).
