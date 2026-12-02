# ACCP/1.0 — Phase 1 status: SPEC ONLY, NOT IMPLEMENTED

The AI Company Communication Protocol (SPEC-1.0 S2) is frozen as a
specification: envelope with 9 mandatory fields, 10 message types
(TASK_ASSIGN, TASK_ACK, TASK_PROGRESS, TASK_HANDOFF, TASK_BLOCKED,
TASK_COMPLETED, REVIEW_REQUEST, APPROVAL_REQUEST, AGENT_HELP,
SYSTEM_ALERT), routing only via the Orchestrator, ACK before work,
heartbeat + lease, failure as a recorded event — never a silent end.

No ACCP code exists in Phase 1. Implementation is Phase 4
(`protocols/accp/`). This file exists so the protocol's status is
unambiguous to anyone reading the repo.
