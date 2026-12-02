# Architecture — Phase 1 (SPEC-1.0, frozen)

Eight decisions (ADR-01…ADR-08), all from SPEC-1.0 S1:

| # | Decision | Value |
|---|----------|-------|
| ADR-01 | Management | Independent Central Orchestrator — sole owner of assignment, state changes, redistribution. Not built in Phase 1 (Phase 2–3). |
| ADR-02 | Admin role | Muse Admin = Chief of Staff + human interface, not a second manager. |
| ADR-03 | Workforce | 6 agents AGT-001…AGT-006, QA independent and mandatory. Registered in Phase 1 (mock/inactive). |
| ADR-04 | Scalability | Modular monolith, designed to split into services; agent identity independent of provider. |
| ADR-05 | Governance | Hybrid Autonomy, 3 levels (SPEC-1.0 S3). Policy Engine is Phase 5. |
| ADR-06 | Interfaces | Web Dashboard + Telegram, one source of truth. Both Phase 6. |
| ADR-07 | Truth | Supabase PostgreSQL is the only source of truth; agents via API only. SQL exists in Phase 1; the project does not. |
| ADR-08 | Automation | n8n is a notification/automation worker only, never a decision-maker. No workflows in Phase 1. |

Phase 1 builds only: repo skeleton, FastAPI core (`apps/api`),
Agent Registry + Organization Manager (`core/agent-manager`),
SQL migrations/seeds/policies, dev auth, tests, docs.
