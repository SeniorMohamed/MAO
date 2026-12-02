-- =============================================================================
-- AI Company — Migration 001: Phase 1 core schema
-- Source: SPEC-1.0 S5 (frozen). Core 6 tables (projects, agents, tasks,
-- task_dependencies, activity_log, approvals) PLUS the Phase 1 registry
-- tables the core needs (organizations, departments, organization_members).
-- SQL FILES ONLY — never executed by Phase 1 code or tests. Execution
-- happens only after a human creates a Supabase project (Phase 1 gate).
-- PostgreSQL / Supabase. No secrets, keys or tokens in this file.
-- =============================================================================

create extension if not exists pgcrypto;

-- ---------------------------------------------------------------------------
-- Organizations — tenant root. Every tenant-owned row carries organization_id.
-- ---------------------------------------------------------------------------
create table if not exists public.organizations (
    id uuid primary key default gen_random_uuid(),
    name text not null,
    slug text not null unique,
    status text not null default 'active' check (status in ('active', 'suspended')),
    description text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table if not exists public.departments (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations (id) on delete cascade,
    name text not null,
    description text,
    created_at timestamptz not null default now(),
    unique (organization_id, name)
);

create table if not exists public.organization_members (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations (id) on delete cascade,
    user_ref text not null,
    role text not null default 'member' check (role in ('owner', 'admin', 'member', 'viewer')),
    created_at timestamptz not null default now(),
    unique (organization_id, user_ref)
);

-- ---------------------------------------------------------------------------
-- Agents — registry (SPEC-1.0 S1). Identity is independent of provider
-- account. No session, token or secret column exists on this table by
-- design; provider credentials live in a server-side secret store.
-- operational_status is operational only: IDLE / BUSY / UNAVAILABLE.
-- ---------------------------------------------------------------------------
create table if not exists public.agents (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations (id) on delete cascade,
    agent_code text not null,
    name text not null,
    department text not null,
    role text not null,
    provider text not null default 'muse',
    capabilities jsonb not null default '[]'::jsonb,
    permissions jsonb not null default '{}'::jsonb,
    configuration jsonb not null default '{}'::jsonb,
    operational_status text not null default 'IDLE'
        check (operational_status in ('IDLE', 'BUSY', 'UNAVAILABLE')),
    last_seen_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique (organization_id, agent_code)
);

-- ---------------------------------------------------------------------------
-- Projects — registry only in Phase 1 (no tasks are created or run yet).
-- ---------------------------------------------------------------------------
create table if not exists public.projects (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations (id) on delete cascade,
    name text not null,
    description text,
    status text not null default 'PLANNING',
    priority int not null default 3 check (priority between 1 and 5),
    repo_url text,
    drive_ref text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- Tasks — the 10 states from SPEC-1.0 S5 are the ONLY allowed values.
--   NEW, READY, ASSIGNED, IN_PROGRESS, BLOCKED, IN_QA_REVIEW,
--   AWAITING_APPROVAL, REWORK, DONE, CANCELLED
-- No task rows are written by Phase 1 code; the table exists so Phase 2
-- has a frozen shape to build on. version implements optimistic
-- concurrency (SPEC-1.0 S4); lease_until implements the execution lease.
-- ---------------------------------------------------------------------------
create table if not exists public.tasks (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations (id) on delete cascade,
    project_id uuid not null references public.projects (id) on delete cascade,
    parent_task_id uuid references public.tasks (id) on delete cascade,
    title text not null,
    description text,
    status text not null default 'NEW' check (status in (
        'NEW', 'READY', 'ASSIGNED', 'IN_PROGRESS', 'BLOCKED',
        'IN_QA_REVIEW', 'AWAITING_APPROVAL', 'REWORK', 'DONE', 'CANCELLED')),
    owner_agent_id uuid references public.agents (id),
    priority int not null default 3 check (priority between 1 and 5),
    input_data jsonb not null default '{}'::jsonb,
    expected_output jsonb not null default '{}'::jsonb,
    acceptance_criteria jsonb not null default '[]'::jsonb,
    result_ref text,
    result_summary text,
    governance_level int not null default 1 check (governance_level between 1 and 3),
    attempt_count int not null default 0,
    max_attempts int not null default 3,
    lease_until timestamptz,
    version int not null default 1,
    due_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    check (parent_task_id is null or parent_task_id <> id)
);

create table if not exists public.task_dependencies (
    task_id uuid not null references public.tasks (id) on delete cascade,
    depends_on_task_id uuid not null references public.tasks (id) on delete cascade,
    dependency_type text not null default 'FINISH_TO_START',
    primary key (task_id, depends_on_task_id),
    check (task_id <> depends_on_task_id)
);

-- ---------------------------------------------------------------------------
-- activity_log — append-only. Application roles get INSERT + SELECT only
-- (see 002_rls_policies.sql); UPDATE/DELETE are denied. One row per
-- event, with from/to status on every state transition.
-- ---------------------------------------------------------------------------
create table if not exists public.activity_log (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations (id) on delete cascade,
    task_id uuid references public.tasks (id) on delete cascade,
    agent_id uuid references public.agents (id) on delete set null,
    actor_type text not null check (actor_type in ('ORCHESTRATOR', 'AGENT', 'HUMAN', 'SYSTEM')),
    event_type text not null,
    from_status text,
    to_status text,
    payload jsonb not null default '{}'::jsonb,
    idempotency_key text,
    created_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- approvals — one row per human decision. PENDING is one-way: once
-- decided or expired it can never be reused for another operation.
-- ---------------------------------------------------------------------------
create table if not exists public.approvals (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations (id) on delete cascade,
    task_id uuid references public.tasks (id) on delete set null,
    action text not null,
    target_resource text not null,
    governance_level int not null check (governance_level between 1 and 3),
    requested_by text not null,
    qa_verdict text,
    status text not null default 'PENDING'
        check (status in ('PENDING', 'APPROVED', 'REJECTED', 'EXPIRED')),
    decided_by text,
    decided_at timestamptz,
    note text,
    expires_at timestamptz,
    created_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- Mandatory indexes since the core (SPEC-1.0 S5).
-- ---------------------------------------------------------------------------
create index if not exists tasks_queue_idx
    on public.tasks (status, priority, created_at);
create index if not exists tasks_org_idx
    on public.tasks (organization_id, status);
create index if not exists events_task_idx
    on public.activity_log (task_id, created_at desc);
create index if not exists agents_status_idx
    on public.agents (organization_id, operational_status);
create index if not exists approvals_org_status_idx
    on public.approvals (organization_id, status);
create index if not exists projects_org_idx
    on public.projects (organization_id, created_at desc);

-- Idempotency: one logical event, one row, per organization (SPEC-1.0 S5).
create unique index if not exists activity_log_idempotency_idx
    on public.activity_log (organization_id, idempotency_key)
    where idempotency_key is not null;
