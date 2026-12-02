"""Task state machine — the 10 states ONLY (SPEC-1.0 S5).

Frozen transition table. Any transition not listed here is rejected
with 400 INVALID_STATE_TRANSITION and nothing is executed.

    NEW               -> READY (deps DONE), CANCELLED (human)
    READY             -> ASSIGNED (Orchestrator), CANCELLED (human)
    ASSIGNED          -> IN_PROGRESS (owner claim), BLOCKED, READY (release),
                         CANCELLED (human)
    IN_PROGRESS       -> BLOCKED, IN_QA_REVIEW (submit), CANCELLED (human)
    BLOCKED           -> ASSIGNED (back to owner), IN_PROGRESS (owner resume),
                         CANCELLED (human)
    IN_QA_REVIEW      -> AWAITING_APPROVAL (QA approve), REWORK (QA rework)
    AWAITING_APPROVAL -> DONE (Mohamed approves), REWORK (Mohamed rejects)
    REWORK            -> IN_PROGRESS (owner resumes), BLOCKED, CANCELLED (human)
    DONE, CANCELLED   -> terminal, no outgoing transitions

Rules (SPEC-1.0 S5):
- One owner only, at any moment.
- No start except from ASSIGNED, by the named owner.
- No jump from IN_PROGRESS to DONE without QA and the approval
  required for the task's governance level.
- Failure is an event, not a state: a failed attempt is logged, the
  attempt counter rises, and the task moves to BLOCKED then REWORK or
  CANCELLED by decision. A task never dies silently.
- Every transition is one activity_log row with from/to status.

This module is importable without the FastAPI app (the directory name
contains a hyphen, so it is not a package): it raises
StateMachineError, which the service layer converts to the SPEC-1.0
error envelope.
"""

STATES = (
    "NEW", "READY", "ASSIGNED", "IN_PROGRESS", "BLOCKED",
    "IN_QA_REVIEW", "AWAITING_APPROVAL", "REWORK", "DONE", "CANCELLED",
)

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "NEW": {"READY", "CANCELLED"},
    "READY": {"ASSIGNED", "CANCELLED"},
    "ASSIGNED": {"IN_PROGRESS", "BLOCKED", "READY", "CANCELLED"},
    "IN_PROGRESS": {"BLOCKED", "IN_QA_REVIEW", "CANCELLED"},
    "BLOCKED": {"ASSIGNED", "IN_PROGRESS", "CANCELLED"},
    "IN_QA_REVIEW": {"AWAITING_APPROVAL", "REWORK"},
    "AWAITING_APPROVAL": {"DONE", "REWORK"},
    "REWORK": {"IN_PROGRESS", "BLOCKED", "CANCELLED"},
    "DONE": set(),
    "CANCELLED": set(),
}

TERMINAL_STATES = {"DONE", "CANCELLED"}


class StateMachineError(Exception):
    """An illegal or unknown state transition."""

    def __init__(self, from_status: str, to_status: str, allowed: set[str] | None = None):
        self.from_status = from_status
        self.to_status = to_status
        self.allowed = sorted(allowed) if allowed is not None else []
        super().__init__(f"Task cannot move from {from_status} to {to_status}.")


def validate_transition(from_status: str, to_status: str) -> None:
    """Raise StateMachineError unless the move is allowed."""
    if from_status not in STATES or to_status not in STATES:
        raise StateMachineError(from_status, to_status)
    if to_status not in ALLOWED_TRANSITIONS[from_status]:
        raise StateMachineError(from_status, to_status,
                                ALLOWED_TRANSITIONS[from_status])


def is_terminal(status: str) -> bool:
    return status in TERMINAL_STATES
