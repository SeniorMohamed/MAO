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


class TaskCreate(BaseModel):
    project_id: str
    parent_task_id: str | None = None
    title: str = Field(min_length=1, max_length=500)
    description: str | None = None
    priority: int = Field(default=3, ge=1, le=5)
    input_data: dict[str, Any] = Field(default_factory=dict)
    expected_output: dict[str, Any] = Field(default_factory=dict)
    acceptance_criteria: list[str] = Field(default_factory=list)
    required_capabilities: list[str] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list)
    governance_level: int = Field(default=1, ge=1, le=3)
    max_attempts: int = Field(default=3, ge=1, le=10)
    due_at: str | None = None
    # Phase 3: explicit fallback provider, set by the Orchestrator
    # only. No silent substitution: the Execution Manager uses it
    # only when it is recorded here. Must name a registered adapter.
    fallback_provider: str | None = None


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    due_at: str | None = None
    input_data: dict[str, Any] | None = None
    expected_output: dict[str, Any] | None = None
    acceptance_criteria: list[str] | None = None
    governance_level: int | None = Field(default=None, ge=1, le=3)
    fallback_provider: str | None = None
    version: int | None = None


class AssignIn(BaseModel):
    agent_id: str | None = None
    reason: str | None = None


class ClaimIn(BaseModel):
    version: int | None = None
    # Phase 5: governance level 2/3 tasks need a recorded Mohamed
    # execution approval before the claim starts execution. The
    # approval id must name an APPROVED approval scoped to
    # execute_task on this task; it is consumed once, on success.
    approval_id: str | None = None


class CompleteIn(BaseModel):
    result_ref: str = Field(min_length=1, max_length=500)
    result_summary: str = Field(min_length=1, max_length=2000)
    evidence: list[str] = Field(default_factory=list)


class ReviewIn(BaseModel):
    verdict: str
    notes: str | None = None

    @field_validator("verdict")
    @classmethod
    def _verdict(cls, v):
        if (v or "").upper() not in ("APPROVED", "REWORK"):
            raise ValueError("verdict must be APPROVED or REWORK")
        return v.upper()


class TaskEventIn(BaseModel):
    event_type: str
    payload: dict[str, Any] = Field(default_factory=dict)


class TaskHeartbeatIn(BaseModel):
    note: str | None = None


class ExecuteIn(BaseModel):
    """POST /tasks/{id}/execute body (Phase 3).

    `provider` defaults to the owner agent's recorded provider. Any
    other value is honoured only when it equals the task's
    `fallback_provider` (Orchestrator-set). `context` is passed to
    the adapter; mock adapters honour `simulate_timeout: true` as a
    deterministic timeout test hook. There is no standalone execute
    endpoint: this runs only on a claimed task, inside the lease.
    """

    provider: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)


class ApprovalRequestIn(BaseModel):
    """POST /api/v1/approvals body (Phase 5).

    One action on one resource, decided by Mohamed only. Sensitive
    actions are always governance level 3. `qa_verdict` records a
    QA verdict behind the request; a level 3 execution approval is
    usable only when it carries qa_verdict APPROVED.
    """
    action: str = Field(min_length=1, max_length=200)
    target_resource: str = Field(min_length=1, max_length=500)
    task_id: str | None = None
    governance_level: int = Field(default=1, ge=1, le=3)
    qa_verdict: str | None = None
    expires_hours: int = Field(default=24, ge=1, le=168)

    @field_validator("qa_verdict")
    @classmethod
    def _qa_verdict(cls, v):
        if v is not None and v not in ("APPROVED", "REWORK"):
            raise ValueError("qa_verdict must be APPROVED or REWORK")
        return v


class ApprovalDecisionIn(BaseModel):
    decision: str
    decided_by: str = Field(min_length=1, max_length=200)
    note: str | None = None

    @field_validator("decision")
    @classmethod
    def _decision(cls, v):
        if (v or "").upper() not in ("APPROVE", "REJECT"):
            raise ValueError("decision must be APPROVE or REJECT")
        return v.upper()


class AccpAckIn(BaseModel):
    """POST /accp/messages/{id}/ack body (Phase 4).

    Phase 5: `approval_id` carries a recorded Mohamed execution
    approval for governance level 2/3 tasks; the ACK starts
    execution, so the approval is required and consumed once, on
    success. Level 1 tasks ignore it."""
    accepted: bool
    reason: str | None = None
    approval_id: str | None = None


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


def task_view(row: dict, dependencies: list[str] | None = None) -> dict:
    return {"id": row["id"], "organization_id": row["organization_id"],
            "project_id": row["project_id"],
            "parent_task_id": row.get("parent_task_id"),
            "title": row["title"], "description": row.get("description"),
            "status": row["status"], "owner_agent_id": row.get("owner_agent_id"),
            "priority": row["priority"],
            "input_data": row.get("input_data") or {},
            "expected_output": row.get("expected_output") or {},
            "acceptance_criteria": row.get("acceptance_criteria") or [],
            "required_capabilities": row.get("required_capabilities") or [],
            "fallback_provider": row.get("fallback_provider"),
            "depends_on": dependencies if dependencies is not None else [],
            "result_ref": row.get("result_ref"),
            "result_summary": row.get("result_summary"),
            "evidence": row.get("evidence") or [],
            "governance_level": row["governance_level"],
            "attempt_count": row["attempt_count"],
            "max_attempts": row["max_attempts"],
            "lease_until": row.get("lease_until"),
            "last_heartbeat_at": row.get("last_heartbeat_at"),
            "version": row["version"], "due_at": row.get("due_at"),
            "created_at": row["created_at"], "updated_at": row.get("updated_at")}


def approval_view(row: dict) -> dict:
    return {"id": row["id"], "organization_id": row["organization_id"],
            "task_id": row.get("task_id"), "action": row["action"],
            "target_resource": row["target_resource"],
            "governance_level": row["governance_level"],
            "requested_by": row["requested_by"],
            "qa_verdict": row.get("qa_verdict"), "status": row["status"],
            "decided_by": row.get("decided_by"),
            "decided_at": row.get("decided_at"), "note": row.get("note"),
            "consumed_at": row.get("consumed_at"),
            "expires_at": row.get("expires_at"),
            "created_at": row["created_at"]}


def message_view(row: dict) -> dict:
    """ACCP message view (Phase 4): the wire envelope plus delivery
    status. The envelope fields are exactly SPEC-1.0 S2's."""
    out = dict(row["wire"])
    out["organization_id"] = row["organization_id"]
    out["status"] = row["status"]
    out["delivered_at"] = row["created_at"]
    return out


def event_view(row: dict) -> dict:
    return {"id": row["id"], "organization_id": row["organization_id"],
            "task_id": row.get("task_id"), "agent_id": row.get("agent_id"),
            "actor_type": row["actor_type"], "event_type": row["event_type"],
            "from_status": row.get("from_status"),
            "to_status": row.get("to_status"), "payload": row.get("payload") or {},
            "idempotency_key": row.get("idempotency_key"),
            "created_at": row["created_at"]}


def adapter_view(name: str, capabilities: list[str], healthy: bool) -> dict:
    return {"name": name, "mock": True, "healthy": healthy,
            "capabilities": capabilities}


def adapter_result_view(result, task_status: str) -> dict:
    return {"task_status": task_status, **result.to_dict()}


def list_response(items: list[dict], next_cursor: str | None = None) -> dict:
    """SPEC-1.0 S4 list shape: items + next_cursor, always."""
    return {"items": items, "next_cursor": next_cursor}
