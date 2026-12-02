# Phase 4 — ACCP/1.0

Implemented (2026-12-02). Spec is frozen in SPEC-1.0 S2; see
`docs/ACCP.md` for the implementation record.

- `envelope.py` — `AccpEnvelope` + validation (9 mandatory fields,
  protocol `ACCP/1.0`).
- `types.py` — the 10 message types + per-type payload schemas.
- `router.py` — Orchestrator-only routing (agent → agent rejected).
- `ack.py` — ACK before work (ACK window = 15-minute lease).
- `heartbeat.py` — heartbeat 60s, lease 15 min, missed heartbeat
  → owner UNAVAILABLE, task BLOCKED, SYSTEM_ALERT.
- `idempotency.py` — replay (same key + same body → same result;
  same key + different body → 409), keys in activity_log.
- `service.py` — send/dispatch orchestration (API calls this).
- API: `apps/api/routers/accp.py` — POST /accp/messages,
  GET /accp/messages, POST /accp/messages/{id}/ack,
  POST /accp/sweep.
