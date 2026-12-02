"""Adapters — /api/v1/adapters (Phase 3, read-only).

Lists the registered provider adapters and their capabilities.
Mock adapters only: no real Muse/Hermes/OpenAI/Anthropic account
is linked, no credentials exist. There is deliberately NO execute
endpoint here: execution runs only through the task flow
(POST /tasks/{id}/execute), on a claimed task, inside the lease,
by the named owner — never as a standalone call that bypasses the
claim/lease/state machine.
"""

from fastapi import APIRouter, Depends, Request

from ..auth import get_tenant_id
from ..errors import ApiError
from ..models import adapter_view, list_response
from ..store import Store
from core.adapters.errors import UnknownProvider
from core.adapters.registry import default_registry

router = APIRouter()


def _store(request: Request) -> Store:
    return request.app.state.store


@router.get("/adapters")
async def list_adapters(request: Request,
                        tenant_id: str = Depends(get_tenant_id)):
    registry = default_registry()
    caps = registry.list_capabilities()
    health = registry.health()
    return list_response([adapter_view(name, caps[name], health[name])
                          for name in registry.providers()])


@router.get("/adapters/{name}")
async def get_adapter(name: str, request: Request,
                      tenant_id: str = Depends(get_tenant_id)):
    registry = default_registry()
    try:
        adapter = registry.get(name)
    except UnknownProvider as exc:
        raise ApiError(400, "UNKNOWN_PROVIDER", str(exc), exc.details)
    return adapter_view(adapter.name, adapter.capabilities(),
                        adapter.health())
