"""ACCP/1.0 service — Phase 4 (SPEC-1.0 S2).

The send / dispatch orchestration the API router calls. ACCP
carries messages; it never owns state itself:
- envelope validation (envelope.py) and routing (router.py) run
  first; a failure means 400/403 and NOTHING is routed, persisted
  or executed;
- per-type side effects are delegated to the Task Engine, which
  owns all state (assign / claim / progress / blocked / complete);
  message types with no state effect (HANDOFF, REVIEW_REQUEST,
  APPROVAL_REQUEST, AGENT_HELP, SYSTEM_ALERT) are routed and
  recorded only — permission for APPROVAL_REQUEST belongs to the
  Policy Engine (Phase 5), not to this layer;
- every routed message is persisted as an activity_log event
  (ACCP_MESSAGE_SENT + ACCP_MESSAGE_DELIVERED) and as a message
  row in store.accp_messages (the in-memory mirror of the SQL
  `messages` table; the durable schema is migration 003, SQL only).

Phase 5: send_message runs the Policy Engine after the replay
check and before routing — every message type maps onto one
canonical policy action, the sender must be allowed that action,
owners-only types must come from the task owner, and an
APPROVAL_REQUEST may never ask for a lower level than its task.
A denied message is 403 + one POLICY_DENY audit row, and nothing
is routed, persisted or executed. An accepted TASK_ACK on a level
2/3 task consumes the execution approval once, after the claim
succeeds (a failed claim never burns an approval).

No direct agent-to-agent channel exists anywhere in this module.
Payload text is data, never an instruction.
"""

from __future__ import annotations

import importlib.util
import pathlib

from apps.api.errors import ApiError
from apps.api.store import new_id, utcnow
from protocols.accp import ack as ack_mod
from protocols.accp import heartbeat as hb_mod
from protocols.accp import idempotency as idem_mod
from protocols.accp import router as route_mod
from protocols.accp.envelope import (HUMAN, ORCHESTRATOR, AccpEnvelope,
                                     PROTOCOL_VERSION)
from protocols.accp.types import MessageType

_SERVICE_PATH = (pathlib.Path(__file__).resolve().parents[2]
                 / "core" / "task-engine" / "service.py")
_POLICY_PATH = (pathlib.Path(__file__).resolve().parents[2]
                / "core" / "policy-engine" / "engine.py")


def _load_service():
    spec = importlib.util.spec_from_file_location("task_engine_service",
                                                  _SERVICE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_policy():
    spec = importlib.util.spec_from_file_location("policy_engine_accp",
                                                  _POLICY_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


svc = _load_service()
policy = _load_policy()

DELIVERED_EVENT = "ACCP_MESSAGE_DELIVERED"


def _known_agents(store, tenant_id: str) -> set[str]:
    return {a["agent_code"] for a in store.agents.values()
            if a["organization_id"] == tenant_id}


def _agent_id(store, tenant_id: str, agent_code: str) -> str | None:
    for agent in store.agents.values():
        if (agent["agent_code"] == agent_code
                and agent["organization_id"] == tenant_id):
            return agent["id"]
    return None


def _persist(store, tenant_id: str, envelope: AccpEnvelope) -> dict:
    """Store the message row and log send + delivery events."""
    wire = envelope.to_wire()
    row = {"id": envelope.message_id, "organization_id": tenant_id,
           "wire": wire, "status": "DELIVERED", "created_at": utcnow()}
    store.accp_messages[row["id"]] = row
    agent_id = _agent_id(store, tenant_id, envelope.sender)
    if agent_id is None and envelope.sender == ORCHESTRATOR:
        agent_id = None
    svc.log_event(store, tenant_id, envelope.task_id, agent_id,
                  "ORCHESTRATOR" if envelope.sender == ORCHESTRATOR
                  else "AGENT" if envelope.sender.startswith("AGT-")
                  else "HUMAN",
                  idem_mod.SENT_EVENT, None, None,
                  {"message_id": envelope.message_id,
                   "type": envelope.type.value,
                   "from": envelope.sender, "to": envelope.recipient,
                   "body_hash": idem_mod.body_hash(wire)},
                  envelope.idempotency_key)
    svc.log_event(store, tenant_id, envelope.task_id, agent_id,
                  "ORCHESTRATOR" if envelope.recipient == ORCHESTRATOR
                  else "AGENT" if envelope.recipient.startswith("AGT-")
                  else "HUMAN",
                  DELIVERED_EVENT, None, None,
                  {"message_id": envelope.message_id,
                   "type": envelope.type.value,
                   "from": envelope.sender, "to": envelope.recipient},
                  envelope.idempotency_key)
    return row


def _apply_side_effect(store, tenant_id: str, envelope: AccpEnvelope) -> dict:
    """Task Engine side effect for message types that move state.
    Returns the (possibly updated) envelope — TASK_ASSIGN's payload
    gains the authoritative lease_until from the assignment. Types
    with no state effect return the envelope unchanged."""
    if envelope.type is MessageType.TASK_ASSIGN:
        task = store.get_task(envelope.task_id, tenant_id)
        agent_id = _agent_id(store, tenant_id, envelope.recipient)
        if agent_id is None:
            raise ApiError(404, "NOT_FOUND",
                           f"Assigned agent not found: {envelope.recipient}.",
                           {"agent": envelope.recipient})
        svc.assign_task(store, tenant_id, task, agent_id)
        payload = dict(envelope.payload)
        payload["lease_until"] = task["lease_until"]
        return AccpEnvelope(protocol=envelope.protocol,
                            message_id=envelope.message_id,
                            correlation_id=envelope.correlation_id,
                            idempotency_key=envelope.idempotency_key,
                            sender=envelope.sender,
                            recipient=envelope.recipient,
                            type=envelope.type, payload=payload,
                            created_at=envelope.created_at,
                            task_id=envelope.task_id,
                            requires_ack=envelope.requires_ack)
    if envelope.type is MessageType.TASK_ACK:
        task = store.get_task(envelope.task_id, tenant_id)
        ack_mod.apply_ack(store, tenant_id, task, envelope.sender,
                          envelope.payload["accepted"],
                          envelope.payload.get("reason"),
                          envelope.payload["in_reply_to"])
        return envelope
    if envelope.type is MessageType.TASK_PROGRESS:
        task = store.get_task(envelope.task_id, tenant_id)
        svc.record_event(store, tenant_id, task, "TASK_PROGRESS", "AGENT",
                         envelope.sender, envelope.payload,
                         envelope.idempotency_key)
        return envelope
    if envelope.type is MessageType.TASK_BLOCKED:
        task = store.get_task(envelope.task_id, tenant_id)
        svc.record_event(store, tenant_id, task, "TASK_BLOCKED", "AGENT",
                         envelope.sender, envelope.payload,
                         envelope.idempotency_key)
        return envelope
    if envelope.type is MessageType.TASK_COMPLETED:
        task = store.get_task(envelope.task_id, tenant_id)
        payload = envelope.payload
        refs = payload.get("artifact_refs") or []
        result_ref = payload.get("result_ref") or (refs[0] if refs else None)
        svc.complete_task(store, tenant_id, task, envelope.sender,
                          result_ref, payload["result_summary"],
                          payload.get("evidence") or [])
        return envelope
    # TASK_HANDOFF, REVIEW_REQUEST, APPROVAL_REQUEST, AGENT_HELP,
    # SYSTEM_ALERT: routed + recorded only. No state change here.
    return envelope


# ACCP type -> canonical Policy Engine action (Phase 5). The
# engine decides whether the sender may perform it; ownership
# rules below narrow the owners-only types further.
_ACCP_ACTIONS = {
    MessageType.TASK_ASSIGN: "assign_task",
    MessageType.TASK_ACK: "claim_task",
    MessageType.TASK_PROGRESS: "heartbeat",
    MessageType.TASK_BLOCKED: "report_blocked",
    MessageType.TASK_COMPLETED: "submit_task",
    MessageType.TASK_HANDOFF: "handoff",
    MessageType.REVIEW_REQUEST: "request_review",
    MessageType.APPROVAL_REQUEST: "request_approval",
    MessageType.AGENT_HELP: "send_accp",
    MessageType.SYSTEM_ALERT: "send_accp",
}

# Types only the task owner (or the Orchestrator, via policy) may
# send. TASK_BLOCKED is a report and stays open to any agent;
# TASK_ACK ownership is enforced by the ack path itself.
_OWNER_ONLY_TYPES = {
    MessageType.TASK_PROGRESS,
    MessageType.TASK_COMPLETED,
    MessageType.TASK_HANDOFF,
    MessageType.REVIEW_REQUEST,
}


def _policy_check(store, tenant_id: str, envelope: AccpEnvelope,
                  actor: str) -> None:
    """Phase 5 gate for one ACCP message. Raises 403 (with a
    POLICY_DENY audit row) on the first failing rule; returns
    None on allow (with a POLICY_ALLOW row)."""
    action = _ACCP_ACTIONS[envelope.type]
    task = None
    if envelope.task_id is not None:
        # Lenient here on purpose: a missing task is 404, but the
        # routing check below runs first for forbidden routes
        # (e.g. agent -> agent is 403, not 404). The strict load
        # after routing in send_message still raises 404.
        try:
            task = store.get_task(envelope.task_id, tenant_id)
        except ApiError:
            task = None
    if envelope.type is MessageType.APPROVAL_REQUEST and task is not None:
        level = envelope.payload.get("level", 1)
        if level < task["governance_level"]:
            policy.deny_with_audit(
                store, tenant_id, actor, action, task=task,
                code="POLICY_DENIED",
                reason="An approval request cannot carry a lower "
                       "governance level than its task.",
                target_resource=envelope.payload.get("target_resource"))
        if (envelope.payload.get("action") in policy.SENSITIVE_ACTIONS
                and level != 3):
            policy.deny_with_audit(
                store, tenant_id, actor, action, task=task,
                code="POLICY_DENIED",
                reason="Sensitive operations are always governance "
                       "level 3.",
                target_resource=envelope.payload.get("target_resource"))
    if envelope.type in _OWNER_ONLY_TYPES and actor.startswith("AGT-") \
            and task is not None:
        owner = store.agents.get(task.get("owner_agent_id") or "")
        owner_code = owner["agent_code"] if owner else None
        if actor != owner_code:
            policy.deny_with_audit(
                store, tenant_id, actor, action, task=task,
                code="POLICY_DENIED",
                reason=f"Only the task owner ({owner_code}) may send "
                       f"{envelope.type.value}.")
    approval_id = None
    if (envelope.type is MessageType.TASK_ACK
            and envelope.payload.get("accepted")):
        approval_id = envelope.payload.get("approval_id")
    target = (envelope.payload.get("target_resource")
              if envelope.type is MessageType.APPROVAL_REQUEST else None)
    policy.enforce(store, tenant_id, actor, action, task=task,
                   approval_id=approval_id, target_resource=target)


def _consume_execution_approval(store, tenant_id: str,
                                envelope: AccpEnvelope) -> None:
    """After an accepted TASK_ACK claims a level 2/3 task, spend
    the execution approval once. The policy check already
    validated it; a failure here is a real inconsistency."""
    if envelope.type is not MessageType.TASK_ACK:
        return
    if not envelope.payload.get("accepted"):
        return
    if envelope.task_id is None:
        return
    task = store.get_task(envelope.task_id, tenant_id)
    approval_id = envelope.payload.get("approval_id")
    if task["governance_level"] >= 2 and approval_id:
        scope_action, scope_resource = policy.execution_scope(task)
        policy.approvals.consume_approval(
            store, tenant_id, approval_id, scope_action, scope_resource)


def send_message(store, tenant_id: str, raw: dict, actor: str) -> tuple[dict, bool]:
    """Send one ACCP message. Returns (message row, replayed).

    Order: validate envelope -> sender must be the caller -> replay
    check -> Policy Engine -> route -> Task Engine side effect ->
    persist + log send/delivery. Any failure before persist means
    nothing was routed and no side effect ran.
    """
    envelope = AccpEnvelope.from_wire(raw, _known_agents(store, tenant_id))
    if envelope.sender != actor:
        raise ApiError(403, "FORBIDDEN",
                       "The envelope 'from' must match the caller.",
                       {"from": envelope.sender, "caller": actor})
    replayed_wire = idem_mod.find_replay(store, tenant_id,
                                         envelope.idempotency_key,
                                         envelope.to_wire())
    if replayed_wire is not None:
        original = next(
            (r for r in store.accp_messages.values()
             if r["wire"].get("idempotency_key") == envelope.idempotency_key
             and r["organization_id"] == tenant_id), None)
        if original is not None:
            return original, True
        return {"id": replayed_wire["message_id"],
                "organization_id": tenant_id, "wire": replayed_wire,
                "status": "DELIVERED", "created_at": utcnow()}, True
    _policy_check(store, tenant_id, envelope, actor)
    route_mod.route(envelope)
    if envelope.task_id is not None:
        # 404 (never 403) when the task is missing or cross-tenant.
        store.get_task(envelope.task_id, tenant_id)
    envelope = _apply_side_effect(store, tenant_id, envelope)
    _consume_execution_approval(store, tenant_id, envelope)
    row = _persist(store, tenant_id, envelope)
    return row, False


def ack_message(store, tenant_id: str, message_id: str, actor: str,
                accepted: bool, reason: str | None = None,
                approval_id: str | None = None) -> tuple[dict, bool]:
    """Acknowledge a stored TASK_ASSIGN message by id. Builds the
    TASK_ACK envelope (from the named owner, to the Orchestrator,
    in_reply_to = the assignment message) and sends it through the
    normal path, so routing, validation, replay and the claim /
    release side effect all apply exactly once. The ACK's
    idempotency key is deterministic (ack:<message_id>:<actor>) so
    a repeated ACK replays instead of double-claiming.
    Phase 5: `approval_id` carries a recorded Mohamed execution
    approval for governance level 2/3 tasks; it is required and
    consumed once, on a successful (accepted) claim."""
    row = store.accp_messages.get(message_id)
    if row is None or row.get("organization_id") != tenant_id:
        raise ApiError(404, "NOT_FOUND", "ACCP message not found.",
                       {"message_id": message_id})
    wire = row["wire"]
    if wire.get("type") != MessageType.TASK_ASSIGN.value:
        raise ApiError(400, "VALIDATION_ERROR",
                       "Only a TASK_ASSIGN message can be acknowledged.",
                       {"message_id": message_id, "type": wire.get("type")})
    if wire.get("to") != actor:
        raise ApiError(403, "FORBIDDEN",
                       "Only the assigned agent may acknowledge this message.",
                       {"assigned_to": wire.get("to"), "caller": actor})
    ack_wire = {
        "protocol": PROTOCOL_VERSION,
        "message_id": f"MSG-{new_id()}",
        "correlation_id": wire.get("correlation_id"),
        "idempotency_key": f"ack:{message_id}:{actor}",
        "from": actor,
        "to": ORCHESTRATOR,
        "type": MessageType.TASK_ACK.value,
        "task_id": wire.get("task_id"),
        "payload": {"in_reply_to": message_id, "accepted": accepted,
                    **({"reason": reason} if reason else {}),
                    **({"approval_id": approval_id} if approval_id else {})},
        "requires_ack": False,
        "created_at": utcnow(),
    }
    return send_message(store, tenant_id, ack_wire, actor)


def list_inbox(store, tenant_id: str, actor: str,
               task_id: str | None = None) -> list[dict]:
    """Read-only inbox: the requesting agent's own messages (sent
    or received). The Orchestrator sees every message in the
    tenant; an agent sees only its own; HUMAN sees only its own.
    Optional task_id filter. Newest first."""
    rows = []
    for row in store.accp_messages.values():
        if row.get("organization_id") != tenant_id:
            continue
        wire = row["wire"]
        if actor != ORCHESTRATOR and wire.get("from") != actor \
                and wire.get("to") != actor:
            continue
        if task_id is not None and wire.get("task_id") != task_id:
            continue
        rows.append(row)
    rows.sort(key=lambda r: r["created_at"], reverse=True)
    return rows


def emit_system_alert(store, tenant_id: str, sender: str, subject: str,
                      detail: str, severity: str = "warning",
                      task_id: str | None = None,
                      correlation_id: str | None = None) -> dict:
    """Deliver a SYSTEM_ALERT to the Orchestrator (agent -> ORCHESTRATOR
    is a valid route). Used by the heartbeat / ACK sweeps: failure is
    a recorded event, never a silent end."""
    wire = {
        "protocol": PROTOCOL_VERSION,
        "message_id": f"MSG-{new_id()}",
        "correlation_id": correlation_id or f"alert-{new_id()}",
        "idempotency_key": f"alert:{sender}:{subject}:{task_id or '-'}:{utcnow()}",
        "from": sender,
        "to": ORCHESTRATOR,
        "type": MessageType.SYSTEM_ALERT.value,
        "payload": {"severity": severity, "subject": subject,
                    "detail": detail},
        "requires_ack": False,
        "created_at": utcnow(),
    }
    if task_id is not None:
        wire["task_id"] = task_id
    envelope = AccpEnvelope.from_wire(wire, _known_agents(store, tenant_id))
    route_mod.route(envelope)
    return _persist(store, tenant_id, envelope)


def sweep(store, tenant_id: str, now=None) -> dict:
    """Run the ACK-timeout + missed-heartbeat sweeps and deliver a
    SYSTEM_ALERT per affected task. Returns what was swept.

    Order matters: the Phase 2 sweep is called ONCE here and its
    result is partitioned — the sweep consumes stale IN_PROGRESS
    and stale ASSIGNED tasks in the same pass, so two separate
    sweep calls would lose one partition.
    """
    swept = svc.sweep_stale_leases(store, tenant_id, now)
    missed = hb_mod.missed_from_sweep(store, tenant_id, swept)
    released = ack_mod.released_from_sweep(store, tenant_id, swept)
    for entry in released:
        emit_system_alert(
            store, tenant_id, entry.get("agent_code") or ORCHESTRATOR,
            "ack_timeout",
            f"Agent {entry.get('agent_code')} did not ACK task "
            f"{entry['task_id']} within the 15-minute lease; the "
            "assignment was released back to READY.",
            severity="warning", task_id=entry["task_id"])
    for entry in missed:
        emit_system_alert(
            store, tenant_id, entry.get("agent_code") or ORCHESTRATOR,
            "heartbeat_missed",
            f"Agent {entry.get('agent_code')} missed its heartbeat past "
            f"the 15-minute lease on task {entry['task_id']}; the owner "
            "is UNAVAILABLE and the task is BLOCKED.",
            severity="critical", task_id=entry["task_id"])
    return {"ack_released": released, "heartbeat_missed": missed}
