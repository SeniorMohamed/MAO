# Phases 3–7 — Index

Coordinator notes, written while Phase 2 is being built in the same
repo (2026-12-02 night). Each file is DESIGN ONLY until its phase
starts. Serialization rule: one phase at a time, full pytest green
before the next, one commit per phase, push verified with
`git ls-remote origin HEAD`.

| Phase | File | Builds |
|---|---|---|
| 3 | `phase3-adapters.md` | Provider Adapters — mock Muse + mock Hermes, registry, capability negotiation. No real API calls, no credentials. |
| 4 | `phase4-accp.md` | ACCP/1.0 — 9-field envelope, 10 message types, Orchestrator-only routing, ACK, heartbeat + lease, idempotency. |
| 5 | `phase5-policy.md` | Policy Engine — 3 governance levels, per-agent matrix enforced at every endpoint, sensitive ops need recorded Mohamed approval, single-use + expiry, audit trail. |
| 6 | `phase6-observability.md` | Read-only dashboard, Telegram notifications only, n8n workflow JSON exports DISABLED. No activation, no public deploy. |
| 7 | `phase7-production.md` | Prod compose profile, health checks, backup/restore notes, security checklist, runbook. Deployment-ready only — NO live deploy. |

## Standing decisions (do not re-decide in any phase)
- **Approver: Mohamed ONLY** (decided 2026-12-02 20:40 EET).
  Hermes in future only through him, never an approver on its own.
- **Blanket go-ahead through Phase 7** (2026-12-02 20:41–20:42 EET);
  Mohamed reviews everything in the morning. Deployment itself
  (live host, public dashboard, n8n activation, real accounts)
  still waits for his morning review.
- **Mock agents only** (AGT-001..AGT-006). No real Muse/Hermes
  sessions, no live API calls, no spending, no deletion, no secret
  changes.
- **Provisional timeouts** (adopt Phase 2's numbers when Phase 2
  lands; if they differ, record the change in the phase note):
  heartbeat 60s, execution lease 15 min, ACK window 5 min.
- **Pilot project: not chosen yet.** Phases 3–7 are built and tested
  with mock tasks; the first real project is Mohamed's decision.

## Morning-review checklist (for Mohamed)
1. Phase 2 commit SHA + test count (from the Phase 2 agent).
2. One SHA + test count per phase 3, 4, 5, 6, 7.
3. Secrets grep clean before every push (recorded per phase).
4. What was deliberately NOT done: no live deploy, no real adapters,
   no n8n activation, no public dashboard, no second approver.
5. Open decisions still waiting on him: pilot project,
   production scope/hosting, whether to activate n8n notifications,
   whether to wire the live Supabase project into the API
   (currently SQL-only migrations + seeds, applied 2026-12-02).
