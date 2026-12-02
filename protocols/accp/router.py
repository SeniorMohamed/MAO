"""ACCP/1.0 routing — Phase 4 (SPEC-1.0 S2).

One rule, no exceptions: every message routes through the
Orchestrator. A message whose `from` AND `to` are both agents is
REJECTED — there is no direct agent-to-agent channel, no side
channel, no fast path around the Orchestrator. An agent-to-agent
request is always built as two messages (agent -> Orchestrator,
then Orchestrator -> agent), so the decision and its reason are
recorded.

Valid routes:
- agent -> ORCHESTRATOR, ORCHESTRATOR -> agent
- ORCHESTRATOR -> HUMAN, HUMAN -> ORCHESTRATOR
  (approvals and human notices go through the Orchestrator too)

Rejected (403 DIRECT_AGENT_MESSAGE_FORBIDDEN):
- agent -> agent, agent -> HUMAN, HUMAN -> agent

Routing itself changes no task state. Every routed message is
persisted as an activity_log event (send + delivery) by the
service layer; this module only decides allow / reject.
"""

from __future__ import annotations

from apps.api.errors import ApiError
from protocols.accp.envelope import HUMAN, ORCHESTRATOR, AccpEnvelope


def _is_agent(identity: str) -> bool:
    return identity.startswith("AGT-")


def route(envelope: AccpEnvelope) -> str:
    """Return "accepted" or raise ApiError 403 for a forbidden route.

    The Orchestrator must be one endpoint of every message. Anything
    else is a direct channel and is rejected before anything is
    persisted or delivered.
    """
    sender, recipient = envelope.sender, envelope.recipient
    if sender == ORCHESTRATOR or recipient == ORCHESTRATOR:
        return "accepted"
    if _is_agent(sender) and _is_agent(recipient):
        raise ApiError(403, "DIRECT_AGENT_MESSAGE_FORBIDDEN",
                       "Direct agent-to-agent messages are forbidden. "
                       "Send to the Orchestrator; it routes onward.",
                       {"from": sender, "to": recipient})
    if _is_agent(sender) and recipient == HUMAN:
        raise ApiError(403, "DIRECT_AGENT_MESSAGE_FORBIDDEN",
                       "Agents never message a human directly. "
                       "Send to the Orchestrator; it routes onward.",
                       {"from": sender, "to": recipient})
    if sender == HUMAN and _is_agent(recipient):
        raise ApiError(403, "DIRECT_AGENT_MESSAGE_FORBIDDEN",
                       "A human never messages an agent directly. "
                       "Send to the Orchestrator; it routes onward.",
                       {"from": sender, "to": recipient})
    raise ApiError(403, "DIRECT_AGENT_MESSAGE_FORBIDDEN",
                   "Every ACCP message routes through the Orchestrator.",
                   {"from": sender, "to": recipient})
