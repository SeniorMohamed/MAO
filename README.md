# AI Company — Phase 1: Company Core

A centrally orchestrated, human-governed organization of specialized
AI agents (SPEC-1.0, frozen in `../your_files/ai-company-phase0-spec/`).
This repo is **Phase 1 only**: the company exists on paper — six
agents registered, no real work yet.

> **Local only.** No GitHub push, no Supabase project, no migration
> executed against a live database, no real Muse account linked, no
> secrets anywhere in this repo.

## What Phase 1 is

- **Repo skeleton** per `00101.docx` §11 (apps / core / adapters /
  protocols / automation / database / security / infrastructure /
  tests / docs). Only Phase 1 parts are filled; everything else is a
  placeholder README marked "Phase X — not built yet".
- **FastAPI core** (`apps/api`, base path `/api/v1`): health,
  organizations, departments, agents (register / list / get / status /
  heartbeat), projects (registry only). In-memory store — zero
  external services, zero credentials to run.
- **Agent Registry** (`core/agent-manager/registry.py`): the single
  source of truth for AGT-001 Muse Admin, AGT-002 Muse Coder,
  AGT-003 Muse n8n, AGT-004 Muse DB, AGT-005 Muse Infra,
  AGT-006 Muse QA — all `IDLE`, mock/inactive, no provider session.
- **Supabase schema as SQL only** (`database/migrations/`): the
  SPEC-1.0 S5 core 6 tables (projects, agents, tasks,
  task_dependencies, activity_log, approvals) plus organizations,
  departments, organization_members — with the 10 task states, RLS
  on all tables, tenant isolation on `organization_id`, and
  idempotency indexes. **Never executed.**
- **Seeds** (`database/seeds/001_seed_registry.sql`): the same 6
  agents, same deterministic UUIDs as the registry.
- **Tests** (`tests/`): pytest, run locally, no live services.

## What is deliberately NOT built

- Task Engine, Orchestrator execution, assignment/claim/complete —
  **Phase 2**.
- ACCP protocol implementation — **Phase 4** (spec frozen in SPEC-1.0 S2).
- Policy Engine, approvals enforcement, audit service — **Phase 5**.
- Provider adapters, any real Muse/Hermes/OpenAI account — **Phase 3**,
  and only after mock-agent tests pass.
- Web dashboard, Telegram bot, n8n workflows — **Phase 6**.
- Any deployment, domain or hosting — **Phase 6**.

## Run locally

```bash
cd ai-company
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn apps.api.main:app --reload --port 8000
```

Health: `curl http://127.0.0.1:8000/health`

Tenant header (local-dev stand-in for Supabase Auth, see
`apps/api/auth.py`): every `/api/v1` call needs
`X-Organization-Id`. The seeded organization id is
`ea66e488-abf7-5321-85f5-8592bb0464a0` (slug `ai-company`).

```bash
curl -H "X-Organization-Id: ea66e488-abf7-5321-85f5-8592bb0464a0" \
  http://127.0.0.1:8000/api/v1/agents
```

## Run tests

```bash
.venv/bin/python -m pytest -v
```

Tests use a fresh in-memory app per test module; no network, no
database, no credentials.

## The next gate — human decisions required

Phase 1 is accepted **only after human review** of this repo. After
acceptance, the following are **separate human decisions** — none of
them is taken by this build:

1. **GitHub repo** — owner account and repo name (proposed:
   `ai-company`). Creating it and pushing this code needs an explicit
   human go-ahead, per project rules.
2. **Supabase project** — which email/account owns it, and the project
   name/region. Only then are `database/migrations/` applied and
   `database/seeds/` run, and Supabase Auth wired in place of the
   dev header.
3. **Pilot project** — the first real project and which agent starts
   it (open since Phase 0; needed before Phase 3).
4. **Approvers** — who besides the owner may approve (before Phase 5).

Until those are decided, the system stays local, mock and unconnected.
