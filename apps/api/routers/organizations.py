"""Organizations — POST/GET /api/v1/organizations (Phase 1)."""

from fastapi import APIRouter, Depends, Header, Request

from ..auth import get_tenant_id
from ..errors import ApiError
from ..models import OrganizationCreate, list_response, org_view
from ..store import Store, new_id, utcnow

router = APIRouter()


def _store(request: Request) -> Store:
    return request.app.state.store


@router.post("/organizations", status_code=201)
async def create_organization(body: OrganizationCreate, request: Request,
                              tenant_id: str = Depends(get_tenant_id),
                              idempotency_key: str | None = Header(default=None)):
    store = _store(request)
    payload = body.model_dump()
    cached = store.idempotency_check(tenant_id, "POST /organizations",
                                     idempotency_key, payload)
    if cached is not None:
        return cached[1]
    slug = body.slug or body.name.lower().replace(" ", "-")
    for org in store.organizations.values():
        if org["slug"] == slug:
            raise ApiError(409, "DUPLICATE_SLUG",
                           "An organization with this slug already exists.",
                           {"slug": slug})
    row = {"id": new_id(), "name": body.name, "slug": slug, "status": "active",
           "description": body.description, "created_at": utcnow(), "updated_at": utcnow()}
    store.organizations[row["id"]] = row
    out = org_view(row)
    store.idempotency_store(tenant_id, "POST /organizations", idempotency_key, payload, 201, out)
    return out


@router.get("/organizations")
async def list_organizations(request: Request, tenant_id: str = Depends(get_tenant_id)):
    store = _store(request)
    # An organization row has no organization_id column — it IS the tenant.
    items = [org_view(o) for o in store.organizations.values() if o["id"] == tenant_id]
    return list_response(items)


@router.get("/organizations/{org_id}")
async def get_organization(org_id: str, request: Request,
                           tenant_id: str = Depends(get_tenant_id)):
    return org_view(_store(request).get_org(org_id, tenant_id))
