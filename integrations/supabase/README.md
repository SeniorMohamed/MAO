# MAO <-> Supabase integration

Prepared by X for REQ-2026-12-06-013 (owner: Mohammed, sole approver;
coordinator: Lara). Date: 2026-12-06 (Africa/Cairo).

## What this is

A minimal, real link between the MAO project (`SeniorMohamed/MAO`) and the
company Supabase project (ref `ounejopbohwdfsxqvssa`), via the Supabase
REST API using the publishable (anon) key only — the same access level the
company platform frontend already uses.

- `mao_supabase_link.py` — stdlib-only Python module:
  - `read_agents()` reads the live company agents registry.
  - `log_activity(...)` appends a row to `agent_activity`.
  - Running it directly performs the end-to-end link test
    (read registry -> write one test activity record -> read it back)
    and prints non-secret evidence only.

## Configuration

Environment variables only. No key is stored in this folder or in any
shared file:

- `SUPABASE_URL` — `https://ounejopbohwdfsxqvssa.supabase.co`
- `SUPABASE_ANON_KEY` — the company publishable key (the same one already
  published in the platform frontend config).

## Intended placement

Target location inside the MAO repo: `integrations/supabase/`
(this package mirrors that path). Placement into the local MAO working
copy is pending: the local copy at `~/workspace/mao-github/MAO` failed an
execution-risk check in X's environment, so X did not write into it or
run git inside it. See the status file `MAO-SUPABASE-LINK-REQ-2026-12-06-013.md`
in X's narmer folder for the exact blocker and the exact step needed.

## Rollback

Fully additive. To roll back:
1. Remove this `integrations/supabase/` package (nothing else is touched).
2. The single test activity row in `agent_activity` is an audit record;
   leave it as evidence (no deletion is authorized under REQ-013 bounds).
3. No schema, permission, or GitHub change was made by this integration.
