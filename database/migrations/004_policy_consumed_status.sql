-- =============================================================================
-- 004_policy_consumed_status.sql — Phase 5 Governance & Policy Engine
-- =============================================================================
-- SQL FILES ONLY — never executed by Phase 5 code or tests. Execution
-- happens only after a human applies it in the Supabase SQL Editor
-- (same gate as migrations 001-003). NOT executed on live Supabase.
--
-- Phase 5 adds one terminal approval status, CONSUMED: an execution
-- approval (e.g. action execute_task) is spent exactly once, when
-- the execution it authorises starts (one claim). A second use is
-- 403 APPROVAL_ALREADY_USED. Close approvals (action close_task)
-- keep their Phase 2 single use by decision and never become
-- CONSUMED.
-- =============================================================================

alter table public.approvals
    add column if not exists consumed_at timestamptz;

-- The original check constraint (migration 001) is auto-named
-- approvals_status_check by PostgreSQL.
alter table public.approvals
    drop constraint if exists approvals_status_check;

alter table public.approvals
    add constraint approvals_status_check
    check (status in ('PENDING', 'APPROVED', 'REJECTED', 'EXPIRED',
                      'CONSUMED'));
