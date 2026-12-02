-- =============================================================================
-- AI Company — Migration 003: Task assignments + execution locks (Phase 2)
-- Source: SPEC-1.0 S5 degree 3, pulled forward by the Phase 2 brief —
-- the Task Engine needs a durable assignment record and an atomic
-- claim lock, and the tasks table itself is unchanged (same columns,
-- same 10 states, no migration of truth).
-- SQL FILES ONLY — never executed by Phase 2 code or tests, and never
-- executed against the live Supabase project by this build. A human
-- applies it in the Supabase SQL Editor when Phase 2 is accepted.
-- PostgreSQL / Supabase. No secrets, keys or tokens in this file.
-- =============================================================================

-- ---------------------------------------------------------------------------
-- task_assignments — one row per assignment decision, with the recorded
-- reason (score + components) so routing is explainable. Only one
-- ACTIVE assignment exists per task; a superseded row is history.
-- ---------------------------------------------------------------------------
create table if not exists public.task_assignments (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations (id) on delete cascade,
    task_id uuid not null references public.tasks (id) on delete cascade,
    agent_id uuid not null references public.agents (id) on delete cascade,
    agent_code text not null,
    score numeric(6, 4) not null,
    reason text not null,
    components jsonb not null default '{}'::jsonb,
    status text not null default 'ACTIVE'
        check (status in ('ACTIVE', 'SUPERSEDED', 'RELEASED')),
    assigned_at timestamptz not null default now(),
    decided_by text not null default 'orchestrator'
);

-- At most one ACTIVE assignment per task (enforced in the API too).
create unique index if not exists task_assignments_one_active_idx
    on public.task_assignments (task_id)
    where status = 'ACTIVE';

create index if not exists task_assignments_agent_idx
    on public.task_assignments (agent_id, assigned_at desc);

-- ---------------------------------------------------------------------------
-- execution_locks — the atomic claim lock (SPEC-1.0 S4/S5). One row per
-- task while it is claimed; lease_until is the 15-minute execution
-- lease, renewed by heartbeat. A second claim finds the row and gets
-- 409 ALREADY_CLAIMED instead of a second execution.
-- ---------------------------------------------------------------------------
create table if not exists public.execution_locks (
    task_id uuid primary key references public.tasks (id) on delete cascade,
    organization_id uuid not null references public.organizations (id) on delete cascade,
    owner_agent_id uuid not null references public.agents (id) on delete cascade,
    lease_until timestamptz not null,
    version int not null default 1,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists execution_locks_lease_idx
    on public.execution_locks (lease_until);

-- ---------------------------------------------------------------------------
-- RLS — same tenant rule as the core: a row is visible only inside its
-- own organization. No anonymous policy: with RLS on and no matching
-- policy, anonymous reads return nothing.
-- ---------------------------------------------------------------------------
alter table public.task_assignments enable row level security;
alter table public.execution_locks enable row level security;

create policy task_assignments_tenant_isolation on public.task_assignments
    for all to authenticated
    using (organization_id = current_setting('app.current_org_id', true)::uuid)
    with check (organization_id = current_setting('app.current_org_id', true)::uuid);

create policy execution_locks_tenant_isolation on public.execution_locks
    for all to authenticated
    using (organization_id = current_setting('app.current_org_id', true)::uuid)
    with check (organization_id = current_setting('app.current_org_id', true)::uuid);
