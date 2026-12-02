"""AI Company API — Phase 5 Governance & Policy Engine.

FastAPI app on /api/v1 (SPEC-1.0 S4). Local development only:
in-memory store, tenant context via X-Organization-Id header
(see auth.py — Supabase Auth replaces it when a project exists).

Run:  uvicorn apps.api.main:app --reload --port 8000
       (from the repo root, with the venv active; port 8000 is
       occupied on this VM — use 8123 or another free port)
"""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .errors import ApiError, api_error_handler, error_response, new_request_id
from .routers import (accp, adapters, agents, approvals, audit,
                      departments, organizations, projects, tasks)
from .routers import health as health_router
from .store import Store

import pathlib

_DASHBOARD_DIR = pathlib.Path(__file__).resolve().parents[1] / "dashboard"


def create_app(store: Store | None = None) -> FastAPI:
    app = FastAPI(title="AI Company API", version="0.7.0-phase7",
                  description="Phase 7 Production readiness (no deploy) — SPEC-1.0. Local dev only.")
    app.state.store = store or Store()

    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError):
        return await api_error_handler(request, exc)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        # SPEC-1.0 S4: validation failures are 400 VALIDATION_ERROR.
        # Pydantic error dicts can hold non-serializable values, so
        # stringify them before putting them in the envelope.
        safe = [{"loc": [str(x) for x in e.get("loc", [])],
                 "msg": str(e.get("msg", "")),
                 "type": str(e.get("type", ""))} for e in exc.errors()]
        return error_response(400, "VALIDATION_ERROR",
                              "Request body failed validation.",
                              {"errors": safe})

    @app.get("/health")
    async def health():
        return {"status": "ok", "service": "ai-company-api",
                "version": "0.7.0-phase7", "spec": "SPEC-1.0"}

    @app.get("/api/v1/health")
    async def health_v1():
        return {"status": "ok", "service": "ai-company-api",
                "version": "0.7.0-phase7", "spec": "SPEC-1.0"}

    app.include_router(organizations.router, prefix="/api/v1", tags=["organizations"])
    app.include_router(departments.router, prefix="/api/v1", tags=["departments"])
    app.include_router(agents.router, prefix="/api/v1", tags=["agents"])
    app.include_router(projects.router, prefix="/api/v1", tags=["projects"])
    app.include_router(tasks.router, prefix="/api/v1", tags=["tasks"])
    app.include_router(adapters.router, prefix="/api/v1", tags=["adapters"])
    app.include_router(accp.router, prefix="/api/v1", tags=["accp"])
    app.include_router(approvals.router, prefix="/api/v1", tags=["approvals", "events", "reports"])
    app.include_router(audit.router, prefix="/api/v1", tags=["audit"])
    app.include_router(health_router.router, prefix="/api/v1", tags=["health"])
    # Phase 6 dashboard: static read-only front-end over the GET
    # API above. StaticFiles serves GET/HEAD only (other methods
    # are 405), so the dashboard cannot write state.
    if _DASHBOARD_DIR.is_dir():
        app.mount("/dashboard", StaticFiles(directory=str(_DASHBOARD_DIR),
                                            html=True), name="dashboard")
    return app


app = create_app()
