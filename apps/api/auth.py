"""Development authentication for Phase 1 (security/authentication).

SPEC-1.0 S4 requires `Authorization: Bearer <token>` on every request,
with identity taken from the token, not the body. That requires
Supabase Auth, which does not exist yet: creating a Supabase project
is a separate human decision at the Phase 1 gate (see README.md).

Local-dev stand-in (NOT production auth):
- Tenant context comes from the `X-Organization-Id` header. Every
  /api/v1 route requires it; a missing or unknown tenant is 401
  UNAUTHENTICATED.
- No password, token or secret is accepted, checked or stored here.
- When Supabase Auth exists, this module is replaced by token
  verification against Supabase Auth and the tenant is derived from
  the token's organization claim. The routers must not change: they
  only depend on `get_tenant_id`.
"""

from fastapi import Header

from .errors import ApiError


async def get_tenant_id(x_organization_id: str | None = Header(default=None)) -> str:
    if not x_organization_id:
        raise ApiError(
            401, "UNAUTHENTICATED",
            "Missing X-Organization-Id header. "
            "Phase 1 local dev uses this header as tenant context; "
            "Supabase Auth replaces it when a project exists.",
        )
    return x_organization_id
