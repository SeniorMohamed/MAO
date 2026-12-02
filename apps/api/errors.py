"""Unified error envelope (SPEC-1.0 S4).

Every error looks like:
    {"error": {"code": "...", "message": "...", "details": {...}},
     "request_id": "REQ-<uuid>"}
"""

import uuid

from fastapi import Request
from fastapi.responses import JSONResponse


def new_request_id() -> str:
    return f"REQ-{uuid.uuid4()}"


def error_response(status: int, code: str, message: str, details: dict | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "error": {"code": code, "message": message, "details": details or {}},
            "request_id": new_request_id(),
        },
    )


class ApiError(Exception):
    """An error that maps directly onto the SPEC-1.0 error model."""

    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or {}


async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    return error_response(exc.status, exc.code, exc.message, exc.details)


# Canonical codes from SPEC-1.0 S4.
UNAUTHORIZED = ("UNAUTHENTICATED", 401)
FORBIDDEN = ("FORBIDDEN", 403)
NOT_FOUND = ("NOT_FOUND", 404)
CROSS_TENANT = ("CROSS_TENANT", 403)  # never returned to clients: cross-tenant reads are 404
VALIDATION = ("VALIDATION_ERROR", 400)
CONFLICT = ("IDEMPOTENCY_CONFLICT", 409)
VERSION_CONFLICT = ("VERSION_CONFLICT", 409)
DUPLICATE = ("DUPLICATE", 409)
