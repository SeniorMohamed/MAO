# Organization Manager — Phase 1 (built, minimal)

Organizations and departments are the tenant root of the system
(SPEC-1.0 S5: every tenant-owned row carries `organization_id`).

Implemented in Phase 1 (in `apps/api`, in-memory store for local dev):
- Organizations: create / list / get, unique `slug` per system.
- Departments: create / list / get, unique name per organization.
- Tenant isolation: a request only ever sees its own organization;
  another organization's resource returns 404, never 403 that leaks
  existence (SPEC-1.0 S5).

Not built yet: human members (`organization_members` exists in the
migration only), Supabase Auth wiring (blocked on the human decision
to create a Supabase project — see README.md, "Next gate"), and
multi-organization administration (Phase 7).
