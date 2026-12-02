"""ACCP/1.0 ACK before work — Phase 4 (SPEC-1.0 S2).

Rule: a TASK_ASSIGN is not work until a TASK_ACK arrives from the
named owner. No ACK -> the assignment is released back to READY,
the event is logged, and reassignment is the Orchestrator's alone
(an agent never reassigns its own task, and never assigns itself).

ACK window (recorded decision): the Phase 4 design note proposed
5 minutes provisionally, "adopt Phase 2 lease/heartbeat numbers
if Phase 2 fixed different ones". Phase 2 DID fix them: the
assignment lease is 15 minutes and assign_task() records it with
the comment "ACK deadline"; sweep_stale_leases() already releases
an un-ACKed ASSIGNED task to READY when that lease expires. So
the ACK window IS the 15-minute lease — the provisional 5 minutes
is NOT adopted, because two different ACK deadlines would
contradict each other. ACK_WINDOW_SECONDS = 15 * 60.

An ACK that arrives after the lease has expired is too late: the
task is released and the ACK is rejected with 422 ACK_TIMEOUT.
"""

from __future__ import annotations

import importlib.util
import pathlib
from datetime import datetime, timezone

from apps.api.errors import ApiError

_SERVICE_PATH = (pathlib.Path(__file__).resolve().parents[2]
                 / "core" / "task-engine" / "service.py")

# The ACK window is the Phase 2 assignment lease (15 minutes).
ACK_WINDOW_SECONDS = 15 * 60
LEASE_MINUTES = 15


def _load_service():
    spec = importlib.util.spec_from_file_location("task_engine_service",
                                                  _SERVICE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


svc = _load_service()


def find_assign_message(store, org_id: str, task_id: str,
                        agent_code: str) -> dict | None:
    """The TASK_ASSIGN message that assigned this task to this
    agent (latest one). Used to check in_reply_to."""
    found = None
    for row in store.accp_messages.values():
        wire = row.get("wire") or {}
        if (row.get("organization_id") == org_id
                and wire.get("type") == "TASK_ASSIGN"
                and wire.get("task_id") == task_id
                and wire.get("to") == agent_code):
            if found is None or wire["created_at"] >= found["wire"]["created_at"]:
                found = row
    return found


def apply_ack(store, tenant_id: str, task: dict, agent_code: str,
              accepted: bool, reason: str | None, in_reply_to: str):
    """Apply a TASK_ACK from the named owner.

    accepted=true  -> claim: ASSIGNED -> IN_PROGRESS (owner only).
    accepted=false -> release: ASSIGNED -> READY, Orchestrator
                      reassigns later; the agent never reassigns.
    Raises 400/403/409/422 through the Task Engine when the task
    is not in a claimable state, the ACK is not from the named
    owner, in_reply_to names no TASK_ASSIGN for this task/agent,
    or the lease (ACK window) has already expired.
    """
    assign_msg = find_assign_message(store, tenant_id, task["id"], agent_code)
    if assign_msg is None or assign_msg["wire"]["message_id"] != in_reply_to:
        raise ApiError(400, "VALIDATION_ERROR",
                       "TASK_ACK.in_reply_to must name the TASK_ASSIGN "
                       "message that assigned this task to this agent.",
                       {"in_reply_to": in_reply_to,
                        "task_id": task["id"], "agent": agent_code})
    lease_until = svc._parse_dt(task.get("lease_until"))
    if task["status"] == "ASSIGNED" and lease_until is not None \
            and lease_until <= datetime.now(timezone.utc):
        # Lease (ACK window) expired without an ACK: release now
        # and refuse the late ACK. The sweep would do the same;
        # doing it here keeps the ACK path self-consistent.
        svc.release_task(store, tenant_id, task)
        raise ApiError(422, "ACK_TIMEOUT",
                       "The ACK window (15-minute lease) expired before "
                       "this TASK_ACK arrived; the assignment was released.",
                       {"task_id": task["id"], "agent": agent_code})
    if accepted:
        return svc.claim_task(store, tenant_id, task, agent_code)
    return svc.release_task(store, tenant_id, task)


def released_from_sweep(store, tenant_id: str, swept: list[dict]) -> list[dict]:
    """Turn already-swept ASSIGNED -> READY entries into the
    released list [{task_id, agent_code}] (owner recovered from the
    TASK_ACK_TIMEOUT event the sweep logged). Reassignment is
    Orchestrator-only."""
    released = []
    for entry in swept:
        if entry.get("from") == "ASSIGNED" and entry.get("to") == "READY":
            owner_code = None
            for event in reversed(store.activity_log):
                if (event.get("task_id") == entry["task_id"]
                        and event.get("event_type") == "TASK_ACK_TIMEOUT"):
                    agent = store.agents.get(event.get("agent_id") or "")
                    owner_code = (agent or {}).get("agent_code")
                    break
            released.append({"task_id": entry["task_id"],
                             "agent_code": owner_code})
    return released


def release_unacked(store, tenant_id: str, now=None) -> list[dict]:
    """Release every assignment whose ACK window expired without a
    TASK_ACK. Delegates to the Phase 2 sweep (the single source of
    truth for lease expiry): ASSIGNED -> READY, assignment
    superseded, TASK_ACK_TIMEOUT event logged. Returns the released
    assignments (task_id + agent_code) so the caller can raise a
    SYSTEM_ALERT for each one. Reassignment is Orchestrator-only.

    NOTE: the Phase 2 sweep consumes stale IN_PROGRESS tasks in the
    same pass. When the caller needs both partitions, sweep once
    and use released_from_sweep() / heartbeat.missed_from_sweep()
    instead of calling this and check_missed_heartbeats() back to
    back (the second call would find nothing left)."""
    swept = svc.sweep_stale_leases(store, tenant_id, now)
    return released_from_sweep(store, tenant_id, swept)
