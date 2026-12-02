"""ACCP/1.0 heartbeat + lease — Phase 4 (SPEC-1.0 S2).

Phase 2 values, adopted unchanged (the Phase 4 design note said
to adopt Phase 2's numbers, and Phase 2 fixed them):
- heartbeat expected every 60 seconds,
- execution lease 15 minutes.

Rules:
- A heartbeat is an explicit act: TASK_PROGRESS messages renew
  the lease (SPEC-1.0 S2: the running task's lease "is renewed by
  TASK_PROGRESS messages"), and so does an explicit heartbeat.
  No other message renews a lease — ever. There is no automatic
  renewal on any message.
- Missed heartbeat past the lease -> the owner is marked
  UNAVAILABLE, the task goes BLOCKED, the event is logged, and a
  SYSTEM_ALERT goes to the Orchestrator. The task never dies
  silently and work is never assumed to continue.
- The stale-lease sweep itself lives in the Task Engine (Phase 2,
  sweep_stale_leases); this module is the ACCP view over it: it
  runs the sweep and turns each stale running task into the
  UNAVAILABLE marking + the alert descriptor the service layer
  delivers.
"""

from __future__ import annotations

import importlib.util
import pathlib

from apps.api.errors import ApiError

_SERVICE_PATH = (pathlib.Path(__file__).resolve().parents[2]
                 / "core" / "task-engine" / "service.py")

# Phase 2 values, adopted unchanged. Do not change them here.
HEARTBEAT_INTERVAL_SECONDS = 60
LEASE_MINUTES = 15


def _load_service():
    spec = importlib.util.spec_from_file_location("task_engine_service",
                                                  _SERVICE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


svc = _load_service()


def record_heartbeat(store, tenant_id: str, task: dict, agent_code: str,
                     note: str | None = None):
    """Explicit heartbeat from the task owner. Renews the 15-minute
    lease and stamps last_heartbeat_at. Only the owner, only while
    IN_PROGRESS — anything else is 400/403 from the Task Engine."""
    return svc.task_heartbeat(store, tenant_id, task, agent_code, note)


def missed_from_sweep(store, tenant_id: str, swept: list[dict]) -> list[dict]:
    """Turn already-swept IN_PROGRESS -> BLOCKED entries into the
    missed-heartbeat list [{task_id, agent_code, escalated}]: the
    owner agent is marked UNAVAILABLE and an alert descriptor is
    returned for the service layer to deliver as a SYSTEM_ALERT
    to the Orchestrator."""
    missed = []
    for entry in swept:
        if entry.get("from") != "IN_PROGRESS" or entry.get("to") != "BLOCKED":
            continue
        owner_code = None
        owner_id = None
        for event in reversed(store.activity_log):
            if (event.get("task_id") == entry["task_id"]
                    and event.get("event_type") == "TASK_STALE"):
                owner_id = event.get("agent_id")
                break
        if owner_id:
            owner = store.agents.get(owner_id)
            if owner is not None:
                owner["operational_status"] = "UNAVAILABLE"
                owner_code = owner.get("agent_code")
        missed.append({"task_id": entry["task_id"],
                       "agent_code": owner_code,
                       "escalated": entry.get("escalated", False)})
    return missed


def check_missed_heartbeats(store, tenant_id: str, now=None) -> list[dict]:
    """Sweep stale leases. For each IN_PROGRESS task whose lease
    expired (missed heartbeat): the task is BLOCKED by the Task
    Engine, the owner agent is marked UNAVAILABLE, and an alert
    descriptor is returned for the service layer to deliver as a
    SYSTEM_ALERT to the Orchestrator.

    Returns [{task_id, agent_code, escalated}] for the newly
    blocked tasks. ASSIGNED tasks swept for a missing ACK are NOT
    returned here — ack.release_unacked() owns those.

    NOTE: the Phase 2 sweep consumes stale ASSIGNED tasks in the
    same pass. When the caller needs both partitions, sweep once
    and use missed_from_sweep() / ack.released_from_sweep()
    instead of calling this and release_unacked() back to back.
    """
    swept = svc.sweep_stale_leases(store, tenant_id, now)
    return missed_from_sweep(store, tenant_id, swept)
