# Authentication — Phase 1 (local-dev stand-in)

SPEC-1.0 S4 requires `Authorization: Bearer <token>` with identity
from the token. That needs Supabase Auth, which does not exist yet.

Local dev (this phase only): tenant context comes from the
`X-Organization-Id` header — see `apps/api/auth.py`. No password,
token or secret is accepted, checked or stored.

When a Supabase project exists (human decision at the Phase 1 gate),
`apps/api/auth.py` is replaced by Supabase Auth token verification;
routers do not change, they only depend on `get_tenant_id`.
