"""In-memory store for Phase 1 local development.

Deliberately NOT a database: Phase 1's durable schema lives in
database/migrations/ as SQL only and is never executed locally.
This store exists so the API, the registry and the tests can run with
zero external services and zero credentials.

Tenant rule (SPEC-1.0 S5): every record carries organization_id, and a
request only sees its own organization. Cross-tenant access returns
404 (NOT_FOUND), never 403, so existence is never leaked.

Idempotency (SPEC-1.0 S4): every POST write accepts an optional
Idempotency-Key header. Same key + same body returns the first
result without re-executing; same key + different body is 409
IDEMPOTENCY_CONFLICT. Keys are scoped per organization + endpoint.
"""

import hashlib
import importlib.util
import json
import pathlib
import uuid
from copy import deepcopy
from datetime import datetime, timezone

from .errors import ApiError

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _load_registry():
    """Load core/agent-manager/registry.py without relying on package imports
    (the directory name contains a hyphen). Single source of truth."""
    path = REPO_ROOT / "core" / "agent-manager" / "registry.py"
    spec = importlib.util.spec_from_file_location("agent_registry", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def new_id() -> str:
    return str(uuid.uuid4())


class Store:
    """One store instance = one isolated dataset (fresh per test app)."""

    def __init__(self):
        self.organizations: dict[str, dict] = {}
        self.departments: dict[str, dict] = {}
        self.agents: dict[str, dict] = {}
        self.projects: dict[str, dict] = {}
        # Phase 2 — Task Engine (SPEC-1.0 S5).
        self.tasks: dict[str, dict] = {}
        self.task_dependencies: list[dict] = []
        self.task_assignments: list[dict] = []
        self.approvals: dict[str, dict] = {}
        # Append-only event log (in-memory mirror of activity_log).
        self.activity_log: list[dict] = []
        # Phase 4 — ACCP messages (in-memory mirror of the SQL
        # `messages` table; durable schema is migration 003, SQL only).
        self.accp_messages: dict[str, dict] = {}
        # (org_id, endpoint, idempotency_key) -> (body_hash, status, payload)
        self._idempotency: dict[tuple, tuple] = {}
        self._seed()

    # -- seeding ---------------------------------------------------------
    def _seed(self):
        reg = _load_registry()
        org = dict(reg.ORGANIZATION)
        org["created_at"] = utcnow()
        org["updated_at"] = org["created_at"]
        self.organizations[org["id"]] = org
        for dept in reg.DEPARTMENTS:
            row = dict(dept)
            row["organization_id"] = org["id"]
            row["created_at"] = utcnow()
            self.departments[row["id"]] = row
        for agent in reg.AGENTS:
            row = deepcopy(agent)
            row["organization_id"] = org["id"]
            row["last_seen_at"] = None
            row["created_at"] = utcnow()
            row["updated_at"] = row["created_at"]
            # Phase 2 quality history: mock agents start at 0.8.
            row["quality_score"] = 0.8
            row["tasks_completed"] = 0
            row["tasks_reworked"] = 0
            # Mock / inactive: no provider session, no token, no secret.
            row["provider_session"] = None
            self.agents[row["id"]] = row

    # -- idempotency ------------------------------------------------------
    def idempotency_check(self, org_id: str, endpoint: str, key: str | None,
                          body: dict) -> tuple | None:
        """Return a cached (status, payload) if this key was seen, else None.
        Raises 409 if the same key was used with a different body."""
        if not key:
            return None
        body_hash = hashlib.sha256(
            json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()
        slot = (org_id, endpoint, key)
        if slot in self._idempotency:
            prev_hash, status, payload = self._idempotency[slot]
            if prev_hash != body_hash:
                raise ApiError(409, "IDEMPOTENCY_CONFLICT",
                               "Idempotency-Key was already used with a different body.",
                               {"key": key})
            return status, deepcopy(payload)
        return None

    def idempotency_store(self, org_id: str, endpoint: str, key: str | None,
                          body: dict, status: int, payload: dict) -> None:
        if not key:
            return
        body_hash = hashlib.sha256(
            json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()
        self._idempotency[(org_id, endpoint, key)] = (body_hash, status, deepcopy(payload))

    # -- tenant-scoped lookups (404 on cross-tenant, never 403) ----------
    def get_org(self, org_id: str, tenant_id: str) -> dict:
        org = self.organizations.get(org_id)
        if org is None or org["id"] != tenant_id:
            raise ApiError(404, "NOT_FOUND", "Organization not found.")
        return org

    def get_department(self, dept_id: str, tenant_id: str) -> dict:
        dept = self.departments.get(dept_id)
        if dept is None or dept["organization_id"] != tenant_id:
            raise ApiError(404, "NOT_FOUND", "Department not found.")
        return dept

    def get_agent(self, agent_id_or_code: str, tenant_id: str) -> dict:
        agent = self.agents.get(agent_id_or_code)
        if agent is None:
            for row in self.agents.values():
                if row["agent_code"] == agent_id_or_code:
                    agent = row
                    break
        if agent is None or agent["organization_id"] != tenant_id:
            raise ApiError(404, "NOT_FOUND", "Agent not found.")
        return agent

    def get_project(self, project_id: str, tenant_id: str) -> dict:
        project = self.projects.get(project_id)
        if project is None or project["organization_id"] != tenant_id:
            raise ApiError(404, "NOT_FOUND", "Project not found.")
        return project

    def get_task(self, task_id: str, tenant_id: str) -> dict:
        task = self.tasks.get(task_id)
        if task is None or task["organization_id"] != tenant_id:
            raise ApiError(404, "NOT_FOUND", "Task not found.")
        return task

    def get_approval(self, approval_id: str, tenant_id: str) -> dict:
        approval = self.approvals.get(approval_id)
        if approval is None or approval["organization_id"] != tenant_id:
            raise ApiError(404, "NOT_FOUND", "Approval not found.")
        return approval

    def list_for_tenant(self, table: dict, tenant_id: str) -> list[dict]:
        return [row for row in table.values() if row["organization_id"] == tenant_id]
