"""Pydantic schemas for /api/v1 (SPEC-1.0 S4).

Conventions: JSON only, UTF-8, all times UTC ISO-8601, storage IDs are
UUIDs, display IDs are AGT-/TSK-/MSG- style. Validation failures are
400 VALIDATION_ERROR (see main.py), never FastAPI's default 422.
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field, field_validator

AGENT_CODE_RE = re.compile(r"^AGT-\d{3}$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str | None = None
    description: str | None = None

    @field_validator("slug")
    @classmethod
    def _slug(cls, v):
        if v is not None and not SLUG_RE.match(v):
            raise ValueError("slug must be lowercase letters, digits and hyphens")
        return v


class DepartmentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None


class AgentCreate(BaseModel):
    agent_code: str
    name: str = Field(min_length=1, max_length=200)
    department: str = Field(min_length=1, max_length=200)
    role: str = Field(min_length=1, max_length=200)
    provider: str = Field(default="muse", min_length=1, max_length=100)
    capabilities: list[str] = Field(default_factory=list)
    permissions: dict[str, Any] = Field(default_factory=dict)

    @field_validator("agent_code")
    @classmethod
    def _code(cls, v):
        if not AGENT_CODE_RE.match(v or ""):
            raise ValueError("agent_code must match AGT-NNN, e.g. AGT-002")
        return v


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    priority: int = Field(default=3, ge=1, le=5)


class HeartbeatIn(BaseModel):
    """Heartbeat body is intentionally empty-ish: the act of calling it
    is the heartbeat. Optional note is recorded nowhere durable in
    Phase 1 (activity_log is SQL-only until Phase 2)."""

    note: str | None = None


# -- response shapes (public views; never include secrets — none exist) --

def org_view(row: dict) -> dict:
    return {"id": row["id"], "name": row["name"], "slug": row["slug"],
            "status": row["status"], "description": row.get("description"),
            "created_at": row["created_at"], "updated_at": row.get("updated_at")}


def dept_view(row: dict) -> dict:
    return {"id": row["id"], "organization_id": row["organization_id"],
            "name": row["name"], "description": row.get("description"),
            "created_at": row["created_at"]}


def agent_view(row: dict) -> dict:
    return {"id": row["id"], "organization_id": row["organization_id"],
            "agent_code": row["agent_code"], "name": row["name"],
            "department": row["department"], "role": row["role"],
            "provider": row["provider"], "capabilities": row["capabilities"],
            "permissions": row["permissions"],
            "operational_status": row["operational_status"],
            "last_seen_at": row["last_seen_at"],
            "created_at": row["created_at"], "updated_at": row.get("updated_at")}


def project_view(row: dict) -> dict:
    return {"id": row["id"], "organization_id": row["organization_id"],
            "name": row["name"], "description": row.get("description"),
            "status": row["status"], "priority": row["priority"],
            "created_at": row["created_at"], "updated_at": row.get("updated_at")}


def list_response(items: list[dict], next_cursor: str | None = None) -> dict:
    """SPEC-1.0 S4 list shape: items + next_cursor, always."""
    return {"items": items, "next_cursor": next_cursor}
