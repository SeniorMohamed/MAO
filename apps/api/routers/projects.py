"""Projects — POST/GET /api/v1/projects (Phase 1, registry only).

A project is a container for future tasks. Creating a project does
not create, assign or run any task — the Task Engine is Phase 2, and
no task endpoints exist in Phase 1.
"""

from fastapi import APIRouter, Depends, Header, Request

from ..auth import get_tenant_id
from ..errors import ApiError
from ..models import ProjectCreate, list_response, project_view
from ..store import Store, new_id, utcnow

router = APIRouter()


def _store(request: Request) -> Store:
    return request.app.state.store


@router.post("/projects", status_code=201)
async def create_project(body: ProjectCreate, request: Request,
                         tenant_id: str = Depends(get_tenant_id),
                         idempotency_key: str | None = Header(default=None)):
    store = _store(request)
    payload = body.model_dump()
    cached = store.idempotency_check(tenant_id, "POST /projects",
                                     idempotency_key, payload)
    if cached is not None:
        return cached[1]
    if tenant_id not in store.organizations:
        raise ApiError(404, "NOT_FOUND", "Organization not found.")
    row = {"id": new_id(), "organization_id": tenant_id, "name": body.name,
           "description": body.description, "status": "PLANNING",
           "priority": body.priority, "created_at": utcnow(), "updated_at": utcnow()}
    store.projects[row["id"]] = row
    out = project_view(row)
    store.idempotency_store(tenant_id, "POST /projects", idempotency_key, payload, 201, out)
    return out


@router.get("/projects")
async def list_projects(request: Request, tenant_id: str = Depends(get_tenant_id)):
    store = _store(request)
    items = [project_view(p) for p in store.list_for_tenant(store.projects, tenant_id)]
    return list_response(items)


@router.get("/projects/{project_id}")
async def get_project(project_id: str, request: Request,
                      tenant_id: str = Depends(get_tenant_id)):
    return project_view(_store(request).get_project(project_id, tenant_id))
