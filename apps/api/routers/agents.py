"""Agents — /api/v1/agents (Phase 1, registry only).

Implemented (SPEC-1.0 S4): register, list, get, status, heartbeat.
NOT implemented: assignment, claiming, task execution, provider
sessions — those are Phase 2–3 (Orchestrator / adapters).

Rules enforced here:
- agent_code must match AGT-NNN and be unique inside the organization
  (409 DUPLICATE_AGENT_CODE). The same code in another organization
  is a different identity and is allowed.
- operational_status defaults to IDLE and is derived, never written
  directly by a client: there is no endpoint that sets it. Heartbeat
  only updates last_seen_at.
- Registration records a mock agent: provider name only, no session,
  no token, no secret (SPEC-1.0 S1).
"""

from fastapi import APIRouter, Depends, Header, Request

from ..auth import get_tenant_id
from ..errors import ApiError
from ..models import AgentCreate, HeartbeatIn, agent_view, list_response
from ..store import Store, new_id, utcnow

router = APIRouter()


def _store(request: Request) -> Store:
    return request.app.state.store


@router.post("/agents", status_code=201)
async def register_agent(body: AgentCreate, request: Request,
                         tenant_id: str = Depends(get_tenant_id),
                         idempotency_key: str | None = Header(default=None)):
    store = _store(request)
    payload = body.model_dump()
    cached = store.idempotency_check(tenant_id, "POST /agents", idempotency_key, payload)
    if cached is not None:
        return cached[1]
    if tenant_id not in store.organizations:
        raise ApiError(404, "NOT_FOUND", "Organization not found.")
    for agent in store.agents.values():
        if (agent["organization_id"] == tenant_id
                and agent["agent_code"] == body.agent_code):
            raise ApiError(409, "DUPLICATE_AGENT_CODE",
                           "An agent with this agent_code already exists in this organization.",
                           {"agent_code": body.agent_code})
    row = {"id": new_id(), "organization_id": tenant_id,
           "agent_code": body.agent_code, "name": body.name,
           "department": body.department, "role": body.role,
           "provider": body.provider, "capabilities": body.capabilities,
           "permissions": body.permissions, "operational_status": "IDLE",
           "last_seen_at": None, "provider_session": None,
           "created_at": utcnow(), "updated_at": utcnow()}
    store.agents[row["id"]] = row
    out = agent_view(row)
    store.idempotency_store(tenant_id, "POST /agents", idempotency_key, payload, 201, out)
    return out


@router.get("/agents")
async def list_agents(request: Request, tenant_id: str = Depends(get_tenant_id),
                      status: str | None = None, department: str | None = None):
    store = _store(request)
    items = store.list_for_tenant(store.agents, tenant_id)
    if status is not None:
        items = [a for a in items if a["operational_status"] == status]
    if department is not None:
        items = [a for a in items if a["department"] == department]
    return list_response([agent_view(a) for a in items])


@router.get("/agents/{agent_id}")
async def get_agent(agent_id: str, request: Request,
                    tenant_id: str = Depends(get_tenant_id)):
    return agent_view(_store(request).get_agent(agent_id, tenant_id))


@router.get("/agents/{agent_id}/status")
async def get_agent_status(agent_id: str, request: Request,
                           tenant_id: str = Depends(get_tenant_id)):
    agent = _store(request).get_agent(agent_id, tenant_id)
    return {"agent_code": agent["agent_code"], "name": agent["name"],
            "operational_status": agent["operational_status"],
            "last_seen_at": agent["last_seen_at"],
            "organization_id": agent["organization_id"]}


@router.post("/agents/{agent_id}/heartbeat")
async def heartbeat(agent_id: str, body: HeartbeatIn, request: Request,
                    tenant_id: str = Depends(get_tenant_id)):
    store = _store(request)
    agent = store.get_agent(agent_id, tenant_id)
    agent["last_seen_at"] = utcnow()
    agent["updated_at"] = agent["last_seen_at"]
    return {"agent_code": agent["agent_code"],
            "operational_status": agent["operational_status"],
            "last_seen_at": agent["last_seen_at"]}
