# Migrations — SQL only, apply in numeric order

1. `001_init_core.sql` — tables, constraints, indexes.
2. `002_rls_policies.sql` — RLS + tenant policies.

Do not edit a migration after it has been applied anywhere; write a
new numbered migration instead (SPEC-1.0 freeze rule).
