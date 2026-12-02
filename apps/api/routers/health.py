"""Agent health / readiness — GET /api/v1/health/agents (Phase 6).

Read-only status source for the dashboard and n8n: one place that
answers "which agents are alive and which leases are stale", so the
dashboard and the notification workflows never compute it
differently.

Definitions (frozen Phase 2 values, SPEC-1.0 S5):
- Heartbeat expected every 60s (HEARTBEAT_INTERVAL_SECONDS). An
  agent is `heartbeat_stale` when it has never heartbeated
  (last_seen_at is None) or its last heartbeat is older than twice
  the interval (120s grace for one missed beat + scheduling lag).
- Lease is 15 minutes (LEASE_MINUTES). A lease is stale when a
  task is IN_PROGRESS and its lease_until is in the past; the
  Task Engine's sweep moves such tasks to BLOCKED, so a non-zero
  count here means the sweep has not run since the lease lapsed.

Tenant-scoped like every /api/v1 read: the response lists only
the caller's organization. No writes, no policy decision, no
secrets — agent rows carry no session, token or credential.
"""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request

from ..auth import get_tenant_id
from ..models import list_response
from ..store import Store, utcnow

router = APIRouter()

HEARTBEAT_INTERVAL_SECONDS = 60
HEARTBEAT_STALE_AFTER_SECONDS = 2 * HEARTBEAT_INTERVAL_SECONDS
LEASE_MINUTES = 15


def _parse_dt(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _store(request: Request) -> Store:
    return request.app.state.store


@router.get("/health/agents")
async def agents_health(request: Request,
                        tenant_id: str = Depends(get_tenant_id)):
    store = _store(request)
    now = datetime.now(timezone.utc)
    stale_at = now - timedelta(seconds=HEARTBEAT_STALE_AFTER_SECONDS)
    agents = store.list_for_tenant(store.agents, tenant_id)
    tasks = store.list_for_tenant(store.tasks, tenant_id)

    stale_leases: list[str] = []
    stale_lease_by_agent: dict[str, int] = {}
    for task in tasks:
        if task["status"] != "IN_PROGRESS":
            continue
        lease_until = _parse_dt(task.get("lease_until"))
        if lease_until is not None and lease_until <= now:
            stale_leases.append(task["id"])
            owner = task.get("owner_agent_id")
            if owner:
                stale_lease_by_agent[owner] = stale_lease_by_agent.get(owner, 0) + 1

    items = []
    stale_agents = 0
    by_status = {"IDLE": 0, "BUSY": 0, "UNAVAILABLE": 0}
    for agent in agents:
        last_seen = _parse_dt(agent.get("last_seen_at"))
        heartbeat_stale = last_seen is None or last_seen < stale_at
        if heartbeat_stale:
            stale_agents += 1
        status = agent["operational_status"]
        by_status[status] = by_status.get(status, 0) + 1
        items.append({
            "agent_code": agent["agent_code"],
            "name": agent["name"],
            "department": agent["department"],
            "role": agent["role"],
            "operational_status": status,
            "last_seen_at": agent["last_seen_at"],
            "heartbeat_stale": heartbeat_stale,
            "stale_lease_count": stale_lease_by_agent.get(agent["id"], 0),
        })
    items.sort(key=lambda a: a["agent_code"])

    return {
        "agents": items,
        "agents_total": len(items),
        "by_operational_status": by_status,
        "stale_agents": stale_agents,
        "stale_leases": stale_leases,
        "stale_lease_count": len(stale_leases),
        "lease_minutes": LEASE_MINUTES,
        "heartbeat_interval_seconds": HEARTBEAT_INTERVAL_SECONDS,
        "heartbeat_stale_after_seconds": HEARTBEAT_STALE_AFTER_SECONDS,
        "checked_at": utcnow(),
        "organization_id": tenant_id,
    }
