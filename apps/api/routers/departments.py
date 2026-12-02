"""Departments — POST/GET /api/v1/departments (Phase 1)."""

from fastapi import APIRouter, Depends, Header, Request

from ..auth import get_tenant_id
from ..errors import ApiError
from ..models import DepartmentCreate, dept_view, list_response
from ..store import Store, new_id, utcnow

router = APIRouter()


def _store(request: Request) -> Store:
    return request.app.state.store


@router.post("/departments", status_code=201)
async def create_department(body: DepartmentCreate, request: Request,
                            tenant_id: str = Depends(get_tenant_id),
                            idempotency_key: str | None = Header(default=None)):
    store = _store(request)
    payload = body.model_dump()
    cached = store.idempotency_check(tenant_id, "POST /departments",
                                     idempotency_key, payload)
    if cached is not None:
        return cached[1]
    if tenant_id not in store.organizations:
        raise ApiError(404, "NOT_FOUND", "Organization not found.")
    for dept in store.departments.values():
        if dept["organization_id"] == tenant_id and dept["name"] == body.name:
            raise ApiError(409, "DUPLICATE_DEPARTMENT",
                           "A department with this name already exists in this organization.",
                           {"name": body.name})
    row = {"id": new_id(), "organization_id": tenant_id, "name": body.name,
           "description": body.description, "created_at": utcnow()}
    store.departments[row["id"]] = row
    out = dept_view(row)
    store.idempotency_store(tenant_id, "POST /departments", idempotency_key, payload, 201, out)
    return out


@router.get("/departments")
async def list_departments(request: Request, tenant_id: str = Depends(get_tenant_id)):
    store = _store(request)
    items = [dept_view(d) for d in store.list_for_tenant(store.departments, tenant_id)]
    return list_response(items)


@router.get("/departments/{dept_id}")
async def get_department(dept_id: str, request: Request,
                         tenant_id: str = Depends(get_tenant_id)):
    return dept_view(_store(request).get_department(dept_id, tenant_id))
