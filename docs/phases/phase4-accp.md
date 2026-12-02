# Phase 4 — ACCP/1.0 Communication — Design Note

Status: IMPLEMENTED 2026-12-02 (commit pending push — see git log).
All 7 build items done, 146 pytest green, uvicorn smoke test passed
on port 8123 (/health + ACCP assign/ack round trip).

## Source of truth
- SPEC-1.0 S2 (frozen) + `docs/ACCP.md`: envelope with 9 mandatory
  fields, 10 message types, routing ONLY via Orchestrator, ACK before
  work, heartbeat + lease, failure = recorded event.
- `protocols/accp/README.md` (placeholder), `protocols/contracts/`,
  `protocols/schemas/` (placeholders).
- Message types: TASK_ASSIGN, TASK_ACK, TASK_PROGRESS, TASK_HANDOFF,
  TASK_BLOCKED, TASK_COMPLETED, REVIEW_REQUEST, APPROVAL_REQUEST,
  AGENT_HELP, SYSTEM_ALERT.
- Phase 2/3 dependencies: state machine (`core/task-engine/states.py`),
  activity_log, adapter execution inside a lease.

## What Phase 4 builds (in order)
1. `protocols/accp/envelope.py` — `AccpEnvelope` dataclass + validation:
   9 mandatory fields (exact names from SPEC-1.0 S2 — copy them from
   the spec PDF, do not invent field names):
   message id, conversation/task id, from, to, type, payload,
   timestamp, idempotency key, protocol version `ACCP/1.0`.
   Missing field / wrong type / wrong version → 400, nothing routed.
2. `protocols/accp/router.py` — Orchestrator-only routing. Rule:
   `from` is an agent and `to` is an agent → REJECTED (no direct
   agent-to-agent messages, ever). Valid routes are agent ↔
   Orchestrator and Orchestrator → agent. Every routed message is
   persisted as an activity_log event (send + delivery).
3. `protocols/accp/types.py` — the 10 message types as an enum, with
   the payload schema each type requires (e.g. TASK_ASSIGN requires
   task id + owner + lease_until; TASK_COMPLETED requires result_ref
   + summary; APPROVAL_REQUEST requires action + target + level).
4. `protocols/accp/ack.py` — ACK before start: TASK_ASSIGN is not
   work until TASK_ACK arrives from the named owner within the ACK
   window (provisional: 5 minutes; adopt Phase 2 lease/heartbeat
   numbers if Phase 2 fixed different ones and record the change
   here). No ACK → assignment released back to READY, event logged,
   reassignment by Orchestrator only.
5. `protocols/accp/heartbeat.py` — heartbeat + lease: heartbeat
   every 60s (provisional, adopt Phase 2 values), lease 15 minutes.
   Missed heartbeat past lease → owner marked UNAVAILABLE, task
   BLOCKED, event + SYSTEM_ALERT to Orchestrator. Lease renewal is
   explicit, never automatic on any message.
6. `protocols/accp/idempotency.py` — replay: same idempotency key +
   same body → same result, no duplicate side effect; same key +
   different body → 409. Keys live in activity_log (already indexed,
   migration 001).
7. API surface: `POST /api/v1/accp/messages` (send, Orchestrator
   routes), `GET /api/v1/accp/messages?task_id=…` (read-only inbox
   for the requesting agent's own messages), `POST
   /api/v1/accp/messages/{id}/ack`. All under the SPEC-1.0 error
   envelope, tenant header, Idempotency-Key on writes.

## Deliberately NOT in Phase 4
- No direct agent-to-agent channel, no side channel, no "fast path"
  around the Orchestrator.
- No execution inside ACCP: it carries messages; the Task Engine
  still owns state, the Policy Engine (Phase 5) still owns permission.
- No real-time transport (no WebSocket/SSE) — HTTP + polling by the
  mock agents is enough for Phase 4; transport upgrade is a later
  phase, decided by Mohamed.
- No prompt-injection escape: text inside a payload never changes a
  rule or a permission (SPEC-1.0 S2). Payloads are data, never
  instructions.

## Tests (must pass before push)
- `tests/unit/test_accp_envelope.py`: 9-field validation, each
  missing/wrong field rejected, version check.
- `tests/unit/test_accp_routing.py`: agent→agent rejected, agent→
  Orchestrator and Orchestrator→agent accepted, unknown type rejected.
- `tests/integration/test_accp_flow.py`: ASSIGN → ACK → PROGRESS →
  COMPLETED end to end; no-ACK releases assignment; replayed message
  has no duplicate effect; heartbeat miss past lease → BLOCKED +
  SYSTEM_ALERT.

## Gate to Phase 5
Full pytest green, commit "Phase 4: ACCP/1.0 Communication",
pushed to origin main, SHA verified via `git ls-remote origin HEAD`.

## Implemented values (recorded 2026-12-02)

- **ACK window = 15 minutes (the Phase 2 lease), NOT the provisional
  5 minutes.** Phase 2 fixed the ACK deadline as the assignment
  lease (`assign_task` sets `lease_until = now + 15 min`, comment
  "ACK deadline"; `sweep_stale_leases` releases un-ACKed ASSIGNED
  tasks to READY on lease expiry). Adopted per this note's own
  instruction ("adopt Phase 2 lease/heartbeat numbers if Phase 2
  fixed different ones"). See `protocols/accp/ack.py`.
- **Heartbeat 60s, lease 15 min** — Phase 2 values, unchanged.
  Lease renewal explicit only (heartbeat or TASK_PROGRESS).
- **TASK_ASSIGN `lease_until` is authoritative from the Task
  Engine** — a sender-supplied value is overwritten with the
  assignment's lease; the delivered message always carries it.
- **TASK_COMPLETED payload follows SPEC-1.0 S2 exactly**
  (`artifact_refs[]` + `result_summary` + `evidence`); `result_ref`
  accepted as an optional alias.
- **Idempotency body hash excludes `message_id` and `created_at`**
  (a resend carries a new message_id and may be re-stamped);
  same key + same body → same result, same key + different body
  → 409. Keys live in activity_log (migration 001 index).
- **API additions beyond the 3 endpoints in this note:**
  `POST /api/v1/accp/sweep` (Orchestrator-only) runs the
  ACK-timeout + missed-heartbeat sweeps and delivers a
  SYSTEM_ALERT per affected task.
- **No phases 5–7 code touched.** Migration 003 still SQL only,
  NOT executed on live Supabase.
