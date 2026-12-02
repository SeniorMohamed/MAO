-- Canonical RLS policy file for review (SPEC-1.0 S5).
-- Mirrors database/migrations/002_rls_policies.sql exactly.
-- Keep the two in sync until Phase 5 consolidates policy management.
-- Apply order: 001_init_core.sql, then 002 (or this file).

-- =============================================================================
-- AI Company — Migration 002: Row Level Security + tenant isolation
-- Source: SPEC-1.0 S5. RLS is enabled on EVERY exposed table from the core.
--
-- How it works: the API (server-side only) sets the tenant for each
-- request with `SET LOCAL app.current_org_id = '<org uuid>'` inside a
-- transaction, then runs as the `authenticated` role. A row is visible
-- only when its organization_id matches that setting. A caller asking
-- for another organization's row gets no row at all — the API returns
-- 404, never 403, so existence is never leaked.
--
-- activity_log is append-only: SELECT + INSERT policies only. No
-- UPDATE or DELETE policy exists, so those operations are denied.
-- There is intentionally no policy for anonymous access: with RLS on
-- and no matching policy, anonymous reads return nothing.
--
-- The same policies are mirrored in database/policies/rls_policies.sql
-- (canonical policy file for review); keep the two in sync until
-- Phase 5 consolidates policy management.
-- =============================================================================

alter table public.organizations enable row level security;
alter table public.departments enable row level security;
alter table public.organization_members enable row level security;
alter table public.agents enable row level security;
alter table public.projects enable row level security;
alter table public.tasks enable row level security;
alter table public.task_dependencies enable row level security;
alter table public.activity_log enable row level security;
alter table public.approvals enable row level security;

-- Tenant predicate used by every policy below.
-- organization_id is carried directly on every tenant-owned row, so no
-- join chain can break isolation (SPEC-1.0 S5).

create policy organizations_tenant_isolation on public.organizations
    for all to authenticated
    using (id = current_setting('app.current_org_id', true)::uuid)
    with check (id = current_setting('app.current_org_id', true)::uuid);

create policy departments_tenant_isolation on public.departments
    for all to authenticated
    using (organization_id = current_setting('app.current_org_id', true)::uuid)
    with check (organization_id = current_setting('app.current_org_id', true)::uuid);

create policy organization_members_tenant_isolation on public.organization_members
    for all to authenticated
    using (organization_id = current_setting('app.current_org_id', true)::uuid)
    with check (organization_id = current_setting('app.current_org_id', true)::uuid);

create policy agents_tenant_isolation on public.agents
    for all to authenticated
    using (organization_id = current_setting('app.current_org_id', true)::uuid)
    with check (organization_id = current_setting('app.current_org_id', true)::uuid);

create policy projects_tenant_isolation on public.projects
    for all to authenticated
    using (organization_id = current_setting('app.current_org_id', true)::uuid)
    with check (organization_id = current_setting('app.current_org_id', true)::uuid);

create policy tasks_tenant_isolation on public.tasks
    for all to authenticated
    using (organization_id = current_setting('app.current_org_id', true)::uuid)
    with check (organization_id = current_setting('app.current_org_id', true)::uuid);

-- task_dependencies has no organization_id of its own: isolation is
-- enforced by the API, which verifies both tasks belong to the tenant
-- before writing a row (see docs/DATABASE.md). The policy below
-- additionally requires both referenced tasks to be tenant-owned.
create policy task_dependencies_tenant_isolation on public.task_dependencies
    for all to authenticated
    using (
        exists (select 1 from public.tasks t
                where t.id = task_dependencies.task_id
                  and t.organization_id = current_setting('app.current_org_id', true)::uuid)
        and exists (select 1 from public.tasks t
                where t.id = task_dependencies.depends_on_task_id
                  and t.organization_id = current_setting('app.current_org_id', true)::uuid)
    )
    with check (
        exists (select 1 from public.tasks t
                where t.id = task_dependencies.task_id
                  and t.organization_id = current_setting('app.current_org_id', true)::uuid)
        and exists (select 1 from public.tasks t
                where t.id = task_dependencies.depends_on_task_id
                  and t.organization_id = current_setting('app.current_org_id', true)::uuid)
    );

-- Append-only log: read + insert only. No UPDATE/DELETE policy on purpose.
create policy activity_log_tenant_select on public.activity_log
    for select to authenticated
    using (organization_id = current_setting('app.current_org_id', true)::uuid);

create policy activity_log_tenant_insert on public.activity_log
    for insert to authenticated
    with check (organization_id = current_setting('app.current_org_id', true)::uuid);

create policy approvals_tenant_isolation on public.approvals
    for all to authenticated
    using (organization_id = current_setting('app.current_org_id', true)::uuid)
    with check (organization_id = current_setting('app.current_org_id', true)::uuid);
