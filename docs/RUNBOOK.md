# Runbook — AI Company API (Phase 7)

Operator: Mohamed. Everything in this runbook is read-only or
reversible unless it says otherwise. Nothing here deploys, pays,
publishes, deletes, or changes a secret.

Conventions used below (local dev; replace the host/port on the
deployment host after the morning review):

- Repo root: the `ai-company` checkout.
- Tenant header: `X-Organization-Id: ea66e488-abf7-5321-85f5-8592bb0464a0`
  (seed organization `ai-company`). Every `/api/v1` call needs it.
- Port 8000 is occupied on the build VM; the examples use 8123.
  On the deployment host the compose profile publishes 8000.

## 1. Start

Local (venv):

```bash
cd ai-company
.venv/bin/uvicorn apps.api.main:app --host 127.0.0.1 --port 8123
```

Production profile (compose, on the deployment host — NOT run in
Phase 7):

```bash
cd ai-company
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml ps
```

## 2. Stop

Local: `Ctrl-C` in the uvicorn terminal, or kill the uvicorn PID.

Production profile:

```bash
docker compose -f docker-compose.prod.yml down
```

`down` stops and removes the container. It deletes no data: the
API's durable state lives in Supabase (once wired), not in the
container. The in-memory dev store is lost on every restart by
design — see §5.

## 3. Restart

```bash
docker compose -f docker-compose.prod.yml restart api
# or: down, then up -d again (same result for a stateless API)
```

After ANY restart, run the verify sequence in §4 before calling
the system healthy.

## 4. Verify after a restart (the smoke sequence)

Run these in order. All must pass. This exact sequence is also
the integration test `tests/integration/test_runbook_smoke.py`.

```bash
BASE=http://127.0.0.1:8123
H="X-Organization-Id: ea66e488-abf7-5321-85f5-8592bb0464a0"

# 1. Liveness — the process answers.
curl -s $BASE/health
# -> {"status": "ok", "service": "ai-company-api", "version": "0.7.0-phase7", "spec": "SPEC-1.0"}

# 2. Readiness — the API can reach its store.
curl -s $BASE/api/v1/health/ready
# -> {"status": "ready", "store_backend": "in-memory", "store_reachable": true, ...}
# A 503 here means: do NOT send traffic; check the store (see §6).

# 3. Agents list — the seeded registry is present (AGT-001..AGT-006).
curl -s -H "$H" $BASE/api/v1/agents
# -> 6 agents, one per role.

# 4. Agent health — no stale heartbeats or leases on a fresh start.
curl -s -H "$H" $BASE/api/v1/health/agents
# -> "stale_agents": 0 on a fresh start (seeded agents have never
#    heartbeated, so a fresh in-memory start reports them stale
#    until their first heartbeat — see the note below).

# 5. One READY task claimed by its mock owner (full flow):
curl -s -H "$H" -X POST $BASE/api/v1/projects -d '{"name":"Smoke"}'
curl -s -H "$H" -X POST $BASE/api/v1/tasks -d '{"project_id":"<id>","title":"Smoke task"}'
curl -s -H "$H" -H "X-Actor-Role: orchestrator" -X POST $BASE/api/v1/tasks/<id>/assign -d '{}'
curl -s -H "$H" -H "X-Actor-Agent: <owner code>" -X POST $BASE/api/v1/tasks/<id>/claim -d '{}'
# -> task status IN_PROGRESS, owner_agent_id set, lease_until ~15 min out.
```

**Fresh-start note on step 4:** the in-memory store seeds agents
with `last_seen_at = null`, so `heartbeat_stale` is true for all
six until each agent's first heartbeat. That is expected on a
fresh start, not an incident. After the first heartbeat cycle
(60s) the count should fall. What is NOT expected: a stale lease
(`stale_lease_count > 0`) on a fresh start — that means a task was
IN_PROGRESS when the process died, and §6 applies.

## 5. Unpause procedure

There is no pause switch in the system: nothing in Phases 0–7
pauses or resumes work, and no scheduled job exists. "Unpause"
means: bring the API back after a stop and re-verify.

1. Start the API (§1).
2. Run the full verify sequence (§4).
3. Check the operations report for work that was mid-flight:
   `GET /api/v1/reports/operations` — tasks in IN_PROGRESS with
   a lease that expired while the API was down are swept to
   BLOCKED by the next sweep; recover them per §6.
4. Tell Mohamed the restart happened and what the verify showed.
   A restart is never silent.

**In-memory caveat:** the dev store does not survive a restart.
Tasks, assignments, approvals and the event log created in a
previous run are gone after a restart. That is a dev-only
property. Once the Supabase wiring lands (human decision, NOT
Phase 7), state survives restarts and this caveat disappears —
the verify sequence stays the same.

## 6. Recover a stuck task

A task is stuck when it sits in BLOCKED, or when its lease has
expired (IN_PROGRESS with `lease_until` in the past — the sweep
moves it to BLOCKED; a non-zero `stale_lease_count` in
`/api/v1/health/agents` means the sweep has not run since the
lease lapsed).

**Correction to the Phase 7 design note:** the note said
"BLOCKED → REWORK → reassign". That path does NOT exist in the
frozen 10-state machine: REWORK is reachable only from
IN_QA_REVIEW (QA rework verdict) and AWAITING_APPROVAL (Mohamed
rejects). The real recovery path is:

1. Find the task and read why it blocked:
   `GET /api/v1/tasks/<id>` and `GET /api/v1/tasks/<id>/events`
   — the TASK_BLOCKED event carries `blocker_type` and `reason`.
2. Mohamed decides (the decision, not the mechanics, is his):
   - **Resume with the same owner:** the owner (or the
     Orchestrator) posts `TASK_UNBLOCKED` to
     `/api/v1/tasks/<id>/events` → task returns to ASSIGNED;
     the owner claims again → IN_PROGRESS, fresh 15-minute lease.
   - **Reassign to a different agent:** unblock to ASSIGNED,
     release the assignment (ASSIGNED → READY), then the
     Orchestrator assigns again — the Assignment Engine picks
     the best eligible agent and records why.
   - **Abandon:** Mohamed only — post `TASK_CANCELLED` with
     `{"decided_by": "mohamed"}` → CANCELLED (terminal).
3. Never edit the state machine, the database, or the in-memory
   store by hand to "fix" a stuck task. If none of the three
   moves above fits, the task stays BLOCKED and the decision
   waits for Mohamed.

**Stale lease without a BLOCKED task:** run the sweep
(`POST /api/v1/tasks/sweep-stale`, Orchestrator) or
`POST /api/v1/accp/sweep` — it moves lease-expired IN_PROGRESS
tasks to BLOCKED with an event, then follow the steps above.

## 7. Stop everything

The "stop everything" procedure — for an incident, a bad deploy,
or Mohamed's order:

```bash
docker compose -f docker-compose.prod.yml down
```

Then, in order:

1. Confirm the API is down: `curl $BASE/health` must fail to
   connect (not return an error page — no process listening).
2. Confirm no n8n workflow can fire: all six workflows in
   `automation/n8n/` are exported DISABLED (`active: false`) and
   were never activated. If any was ever activated (only Mohamed
   can do that, in the n8n UI), deactivate it in the n8n UI now.
3. Confirm the Telegram bot sends nothing: the bot has no
   polling loop and no webhook (Phase 6 skeleton, notifications
   only). Nothing to stop; verify no process is running it.
4. Tell Mohamed: what was stopped, why, and that the dashboard
   (`/dashboard/`) is down with the API — it is served by the
   API process, so stopping the API stops the dashboard too.
5. Do NOT delete data, containers' images, or the repo as part
   of a stop. Restart is §1 + §4.

## 8. What this runbook does NOT cover

- Deploying to a host (separate step, after Mohamed's morning
  review — Phase 7 ends at "ready to deploy").
- Applying migrations 003/004 to live Supabase (human step, in
  the Supabase SQL Editor; see `infrastructure/deployment/BACKUP_RESTORE.md`).
- Wiring Supabase Auth into the API (human decision, NOT Phase 7).
- Activating n8n workflows or making the dashboard public
  (Mohamed's decision, in the n8n UI / at deploy time).
