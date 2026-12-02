"""ACCP/1.0 — /api/v1/accp (Phase 4, SPEC-1.0 S2).

- POST /accp/messages            send one ACCP message (Orchestrator routes)
- GET  /accp/messages?task_id=… read-only inbox: the caller's own messages
- POST /accp/messages/{id}/ack  acknowledge a TASK_ASSIGN by id
- POST /accp/sweep               Orchestrator-only: ACK-timeout + heartbeat sweep

Actor identity (local dev, same headers as the Task Engine):
- X-Actor-Role: orchestrator   -> ORCHESTRATOR
- X-Actor-Agent: AGT-00N       -> that agent (must be registered)
- X-Actor-Human: mohamed       -> HUMAN (Mohamed only; Hermes is never
  an approver and never speaks as a human here)

The envelope 'from' must match the caller (403 otherwise). Writes
accept an Idempotency-Key header (SPEC-1.0 S4, endpoint-scoped,
same rule as the other routers) AND the envelope's own
idempotency_key (SPEC-1.0 S2, logical-message scoped, keys live in
activity_log). All errors use the SPEC-1.0 error envelope.
"""

import importlib.util
import pathlib

from fastapi import APIRouter, Depends, Header, Request, Response

from ..auth import get_tenant_id
from ..errors import ApiError
from ..models import AccpAckIn, list_response, message_view
from ..store import Store

router = APIRouter()

_SERVICE_PATH = (pathlib.Path(__file__).resolve().parents[3]
                 / "protocols" / "accp" / "service.py")


def _load_accp():
    spec = importlib.util.spec_from_file_location("accp_service",
                                                  _SERVICE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


accp = _load_accp()


def _store(request: Request) -> Store:
    return request.app.state.store


def _actor(role: str | None, agent_code: str | None,
           human: str | None) -> str:
    """Resolve the caller to an ACCP identity. Exactly one actor
    header must be present; HUMAN is Mohamed only."""
    if (role or "").strip().lower() == "orchestrator":
        return "ORCHESTRATOR"
    if agent_code:
        return agent_code.strip().upper()
    if human:
        if human.strip().lower() != "mohamed":
            raise ApiError(403, "FORBIDDEN",
                           "Only Mohamed may act as HUMAN.",
                           {"human": human})
        return "HUMAN"
    raise ApiError(403, "FORBIDDEN",
                   "This operation requires an actor header: "
                   "X-Actor-Role: orchestrator, X-Actor-Agent: AGT-00N, "
                   "or X-Actor-Human: mohamed.",
                   {})


def _require_orchestrator(role: str | None):
    if (role or "").strip().lower() != "orchestrator":
        raise ApiError(403, "FORBIDDEN",
                       "Only the Orchestrator may perform this operation.",
                       {"required_actor": "orchestrator"})


@router.post("/accp/messages", status_code=201)
async def send_message(request: Request, response: Response,
                       tenant_id: str = Depends(get_tenant_id),
                       role: str | None = Header(default=None, alias="X-Actor-Role"),
                       agent_code: str | None = Header(default=None, alias="X-Actor-Agent"),
                       human: str | None = Header(default=None, alias="X-Actor-Human"),
                       idempotency_key: str | None = Header(default=None)):
    actor = _actor(role, agent_code, human)
    store = _store(request)
    try:
        raw = await request.json()
    except Exception:
        raise ApiError(400, "VALIDATION_ERROR",
                       "ACCP message body must be a JSON object.", {})
    if not isinstance(raw, dict):
        raise ApiError(400, "VALIDATION_ERROR",
                       "ACCP message body must be a JSON object.", {})
    # HTTP-level idempotency (SPEC-1.0 S4): same header key + same
    # body returns the first result; different body is 409.
    cached = store.idempotency_check(tenant_id, "POST /accp/messages",
                                     idempotency_key, raw)
    if cached is not None:
        return cached[1]
    row, replayed = accp.send_message(store, tenant_id, raw, actor)
    out = message_view(row)
    out["replayed"] = replayed
    status = 200 if replayed else 201
    response.status_code = status
    store.idempotency_store(tenant_id, "POST /accp/messages",
                            idempotency_key, raw, status, out)
    return out


@router.get("/accp/messages")
async def list_messages(request: Request,
                        tenant_id: str = Depends(get_tenant_id),
                        task_id: str | None = None,
                        role: str | None = Header(default=None, alias="X-Actor-Role"),
                        agent_code: str | None = Header(default=None, alias="X-Actor-Agent"),
                        human: str | None = Header(default=None, alias="X-Actor-Human")):
    actor = _actor(role, agent_code, human)
    store = _store(request)
    rows = accp.list_inbox(store, tenant_id, actor, task_id)
    return list_response([message_view(r) for r in rows])


@router.post("/accp/messages/{message_id}/ack")
async def ack_message(message_id: str, body: AccpAckIn, request: Request,
                      tenant_id: str = Depends(get_tenant_id),
                      role: str | None = Header(default=None, alias="X-Actor-Role"),
                      agent_code: str | None = Header(default=None, alias="X-Actor-Agent"),
                      human: str | None = Header(default=None, alias="X-Actor-Human"),
                      idempotency_key: str | None = Header(default=None)):
    actor = _actor(role, agent_code, human)
    store = _store(request)
    payload = body.model_dump()
    cached = store.idempotency_check(
        tenant_id, f"POST /accp/messages/{message_id}/ack",
        idempotency_key, payload)
    if cached is not None:
        return cached[1]
    row, replayed = accp.ack_message(store, tenant_id, message_id, actor,
                                     body.accepted, body.reason,
                                     body.approval_id)
    out = message_view(row)
    out["replayed"] = replayed
    store.idempotency_store(
        tenant_id, f"POST /accp/messages/{message_id}/ack",
        idempotency_key, payload, 200, out)
    return out


@router.post("/accp/sweep")
async def sweep(request: Request,
                tenant_id: str = Depends(get_tenant_id),
                role: str | None = Header(default=None, alias="X-Actor-Role")):
    """Orchestrator-only: release un-ACKed assignments, block tasks
    whose heartbeat missed the lease, mark those owners UNAVAILABLE,
    and deliver a SYSTEM_ALERT per affected task. Failure is a
    recorded event, never a silent end."""
    _require_orchestrator(role)
    store = _store(request)
    return accp.sweep(store, tenant_id)
