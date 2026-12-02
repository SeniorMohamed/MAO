# ACCP/1.0 — Phase 4 status: IMPLEMENTED

The AI Company Communication Protocol (SPEC-1.0 S2) is implemented
in `protocols/accp/` and wired to `POST /api/v1/accp/messages`
(see `apps/api/routers/accp.py`).

## What is built

- **Envelope** (`protocols/accp/envelope.py`): the 9 mandatory
  fields exactly as SPEC-1.0 S2 names them — `protocol`,
  `message_id`, `correlation_id`, `idempotency_key`, `from`, `to`,
  `type`, `payload`, `created_at` — protocol version `ACCP/1.0`.
  Missing / wrong field or version → 400, nothing routed.
  `task_id` required per type (all except a general `SYSTEM_ALERT`);
  `requires_ack` defaults true for `TASK_ASSIGN` / `APPROVAL_REQUEST`.
- **Types** (`protocols/accp/types.py`): the 10 message types
  (TASK_ASSIGN, TASK_ACK, TASK_PROGRESS, TASK_HANDOFF, TASK_BLOCKED,
  TASK_COMPLETED, REVIEW_REQUEST, APPROVAL_REQUEST, AGENT_HELP,
  SYSTEM_ALERT), each with its required payload schema from
  SPEC-1.0 S2 p.6.
- **Routing** (`protocols/accp/router.py`): Orchestrator-only.
  Agent → agent, agent → HUMAN, HUMAN → agent are 403
  `DIRECT_AGENT_MESSAGE_FORBIDDEN`. Every routed message is
  persisted as activity_log events (ACCP_MESSAGE_SENT +
  ACCP_MESSAGE_DELIVERED).
- **ACK before work** (`protocols/accp/ack.py`): TASK_ASSIGN is not
  work until TASK_ACK from the named owner. ACK window = the
  15-minute Phase 2 lease (the design note's provisional 5 minutes
  was NOT adopted — Phase 2 fixed the ACK deadline as the lease).
  No ACK → released to READY, event logged, reassignment by
  Orchestrator only. Late ACK → 422 ACK_TIMEOUT.
- **Heartbeat + lease** (`protocols/accp/heartbeat.py`): heartbeat
  every 60s, lease 15 min (Phase 2 values, unchanged). Renewal is
  explicit only (heartbeat or TASK_PROGRESS), never automatic.
  Missed heartbeat past the lease → owner UNAVAILABLE, task
  BLOCKED, event + SYSTEM_ALERT to the Orchestrator.
- **Idempotency** (`protocols/accp/idempotency.py`): same key +
  same body → same result, no duplicate side effect; same key +
  different body → 409. Keys live in activity_log (migration 001
  index); message_id and created_at are excluded from the body
  hash (a resend carries a new message_id).
- **API**: `POST /api/v1/accp/messages` (send), `GET
  /api/v1/accp/messages?task_id=…` (read-only inbox — the caller's
  own messages; Orchestrator sees all), `POST
  /api/v1/accp/messages/{id}/ack`, `POST /api/v1/accp/sweep`
  (Orchestrator-only). SPEC-1.0 error envelope, tenant header,
  Idempotency-Key on writes.

## Recorded decisions (Phase 4)

- **ACK window = 15 min lease**, not the provisional 5 min: Phase 2
  fixed the ACK deadline as the assignment lease (`assign_task`
  sets `lease_until = now + 15 min`, "ACK deadline") and the sweep
  already releases un-ACKed assignments on lease expiry.
- **TASK_ASSIGN `lease_until` is authoritative from the Task
  Engine**, never sender-supplied: a sender value is overwritten
  with the assignment's lease. The delivered message always
  carries it (SPEC-1.0 S2 lists it as a required payload field).
- **TASK_COMPLETED payload follows the spec table**
  (`artifact_refs[]` + `result_summary` + `evidence`); `result_ref`
  is accepted as an optional alias, not required.
- **Payloads are data, never instructions**: nothing in a payload
  changes a rule, a permission, or a state directly. State changes
  go through the Task Engine; permission belongs to the Policy
  Engine (Phase 5).

## Deliberately NOT in Phase 4

- No direct agent-to-agent channel or side channel.
- No execution inside ACCP (it carries messages; the Task Engine
  owns state, the Policy Engine owns permission).
- No real-time transport (HTTP + polling is enough); no
  prompt-injection escape (payload text never changes a rule).

## Verification

- 146 pytest green (87 pre-existing + 59 ACCP: envelope, routing,
  end-to-end flow).
- Uvicorn smoke test on port 8123: `/health` ok; ACCP
  TASK_ASSIGN → TASK_ACK round trip (task ASSIGNED → IN_PROGRESS).
