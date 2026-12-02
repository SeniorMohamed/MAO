"""Task Engine service — Phase 2 (SPEC-1.0 S4/S5).

Pure logic over the in-memory Store. Routers call these functions;
they raise ApiError (already in the SPEC-1.0 envelope) and never
touch HTTP directly.

Frozen Phase 2 decisions (recorded here and in docs/TASK_ENGINE.md):
- Heartbeat expected every 60s; execution lease 15 minutes.
- max_attempts default 3 (SPEC-1.0 open decision, Phase 2 default).
- Approver is Mohamed ONLY (decided_by must be exactly "mohamed").
  Hermes is NOT an approver — it may only act through Mohamed, and
  no code path grants it (or any agent) a decision right.
- Assignment is the Orchestrator's alone; an agent never assigns
  itself or another agent, and never reassigns its own task.

Actor identity in local dev comes from headers (see routers/tasks.py):
X-Actor-Role: orchestrator | X-Actor-Agent: AGT-002 |
X-Actor-Human: mohamed. Supabase Auth replaces this in Phase 3+.
"""

import importlib.util
import pathlib
from datetime import datetime, timedelta, timezone

from apps.api.errors import ApiError
from apps.api.store import new_id, utcnow

_HERE = pathlib.Path(__file__).resolve().parent


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, _HERE / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_states = _load("task_engine_states", "states.py")
_assignment = _load("task_engine_assignment", "assignment.py")

HEARTBEAT_INTERVAL_SECONDS = 60
LEASE_MINUTES = 15
LEASE = timedelta(minutes=LEASE_MINUTES)
APPROVAL_EXPIRY_HOURS = 24

# The only human who may decide an approval. Hermes — or any agent —
# is never an approver; it acts only through Mohamed.
ONLY_APPROVER = "mohamed"

QA_AGENT_CODE = "AGT-006"


def _parse_dt(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _now_dt() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def _known_providers() -> list[str]:
    """Registered adapter names (Phase 3, mock only). Loaded lazily
    so this module stays importable without the adapter package."""
    from core.adapters.registry import default_registry
    return default_registry().providers()


def _validate_provider(name, field="fallback_provider"):
    if name is None:
        return
    if name not in _known_providers():
        raise ApiError(400, "UNKNOWN_PROVIDER",
                       f"No adapter is registered for provider '{name}'.",
                       {field: name, "known_providers": _known_providers()})


# -- events ---------------------------------------------------------------
def log_event(store, org_id, task_id, agent_id, actor_type, event_type,
              from_status, to_status, payload=None, idempotency_key=None):
    row = {"id": new_id(), "organization_id": org_id, "task_id": task_id,
           "agent_id": agent_id, "actor_type": actor_type,
           "event_type": event_type, "from_status": from_status,
           "to_status": to_status, "payload": payload or {},
           "idempotency_key": idempotency_key, "created_at": utcnow()}
    store.activity_log.append(row)
    return row


def _transition(store, task, to_status, actor_type, event_type,
                agent_id=None, payload=None, idempotency_key=None):
    """The single state-change path: validate, move, log, bump version."""
    from_status = task["status"]
    try:
        _states.validate_transition(from_status, to_status)
    except _states.StateMachineError as exc:
        raise ApiError(400, "INVALID_STATE_TRANSITION", str(exc),
                       {"from_status": from_status, "to_status": to_status,
                        "allowed": exc.allowed})
    task["status"] = to_status
    task["version"] += 1
    task["updated_at"] = utcnow()
    log_event(store, task["organization_id"], task["id"], agent_id,
              actor_type, event_type, from_status, to_status,
              payload, idempotency_key)
    return task


def _check_version(task, version):
    if version is not None and version != task["version"]:
        raise ApiError(409, "VERSION_CONFLICT",
                       "Task version does not match the current version; re-read the task.",
                       {"current_version": task["version"],
                        "provided_version": version})


def _running_counts(store, tenant_id):
    counts = {}
    for t in store.tasks.values():
        if (t["organization_id"] == tenant_id
                and t["status"] == "IN_PROGRESS" and t.get("owner_agent_id")):
            counts[t["owner_agent_id"]] = counts.get(t["owner_agent_id"], 0) + 1
    return counts


def _refresh_agent_status(store, agent_id):
    agent = store.agents.get(agent_id)
    if agent is None:
        return
    running = _running_counts(store, agent["organization_id"]).get(agent_id, 0)
    agent["operational_status"] = "BUSY" if running > 0 else "IDLE"
    agent["updated_at"] = utcnow()


def _dependencies(store, task_id):
    return [d for d in store.task_dependencies if d["task_id"] == task_id]


def _dependencies_done(store, task):
    for dep in _dependencies(store, task["id"]):
        other = store.tasks.get(dep["depends_on_task_id"])
        if other is None or other["status"] != "DONE":
            return False
    return True


def refresh_readiness(store, tenant_id, task, actor_type="ORCHESTRATOR"):
    """NEW -> READY when every dependency is DONE (vacuously true with
    no dependencies). Returns True when the task was promoted."""
    if task["status"] != "NEW":
        return False
    if not _dependencies_done(store, task):
        return False
    _transition(store, task, "READY", actor_type, "TASK_READY")
    return True


def refresh_all_readiness(store, tenant_id):
    for task in list(store.tasks.values()):
        if task["organization_id"] == tenant_id:
            refresh_readiness(store, tenant_id, task)


def _detect_cycle(store, tenant_id, new_task_id, depends_on):
    """DFS from each dependency back through the graph; a path that
    reaches new_task_id is a cycle. Raises 400 CYCLIC_DEPENDENCY."""
    graph = {}
    for dep in store.task_dependencies:
        graph.setdefault(dep["task_id"], []).append(dep["depends_on_task_id"])
    graph[new_task_id] = list(depends_on)
    stack, seen = list(depends_on), set()
    while stack:
        node = stack.pop()
        if node == new_task_id:
            raise ApiError(400, "CYCLIC_DEPENDENCY",
                           "Dependencies would create a cycle.",
                           {"task_id": new_task_id})
        if node in seen:
            continue
        seen.add(node)
        stack.extend(graph.get(node, []))


# -- create / read / patch --------------------------------------------------
def create_task(store, tenant_id, body: dict):
    if tenant_id not in store.organizations:
        raise ApiError(404, "NOT_FOUND", "Organization not found.")
    project = store.get_project(body["project_id"], tenant_id)
    parent_id = body.get("parent_task_id")
    if parent_id:
        parent = store.tasks.get(parent_id)
        if parent is None or parent["organization_id"] != tenant_id:
            raise ApiError(404, "NOT_FOUND", "Parent task not found.")
        if parent["project_id"] != project["id"]:
            raise ApiError(400, "VALIDATION_ERROR",
                           "Parent task belongs to a different project.",
                           {"parent_task_id": parent_id})
    depends_on = body.get("depends_on") or []
    for dep_id in depends_on:
        dep = store.tasks.get(dep_id)
        if dep is None or dep["organization_id"] != tenant_id:
            raise ApiError(404, "NOT_FOUND",
                           "Dependency task not found.", {"task_id": dep_id})
        if dep["project_id"] != project["id"]:
            raise ApiError(400, "VALIDATION_ERROR",
                           "Dependency belongs to a different project.",
                           {"task_id": dep_id})
    task_id = new_id()
    _detect_cycle(store, tenant_id, task_id, depends_on)
    _validate_provider(body.get("fallback_provider"))
    now = utcnow()
    row = {"id": task_id, "organization_id": tenant_id,
           "project_id": project["id"], "parent_task_id": parent_id,
           "title": body["title"], "description": body.get("description"),
           "status": "NEW", "owner_agent_id": None,
           "priority": body.get("priority", 3),
           "input_data": body.get("input_data") or {},
           "expected_output": body.get("expected_output") or {},
           "acceptance_criteria": body.get("acceptance_criteria") or [],
           "required_capabilities": body.get("required_capabilities") or [],
           "result_ref": None, "result_summary": None, "evidence": [],
           "governance_level": body.get("governance_level", 1),
           "fallback_provider": body.get("fallback_provider"),
           "attempt_count": 0, "max_attempts": body.get("max_attempts", 3),
           "lease_until": None, "last_heartbeat_at": None,
           "version": 1, "due_at": body.get("due_at"), "created_at": now,
           "updated_at": now}
    store.tasks[task_id] = row
    for dep_id in depends_on:
        store.task_dependencies.append(
            {"task_id": task_id, "depends_on_task_id": dep_id,
             "dependency_type": "FINISH_TO_START"})
    log_event(store, tenant_id, task_id, None, "ORCHESTRATOR", "TASK_CREATED",
              None, "NEW", {"title": row["title"], "depends_on": depends_on,
                            "parent_task_id": parent_id})
    return row


def patch_task(store, tenant_id, task, body: dict):
    """PATCH never changes status, owner or version directly (SPEC-1.0 S4)."""
    _check_version(task, body.get("version"))
    if "fallback_provider" in body:
        _validate_provider(body.get("fallback_provider"))
    for field in ("title", "description", "priority", "due_at",
                  "input_data", "expected_output", "acceptance_criteria",
                  "governance_level", "fallback_provider"):
        if field in body and body[field] is not None:
            task[field] = body[field]
    task["version"] += 1
    task["updated_at"] = utcnow()
    log_event(store, tenant_id, task["id"], task.get("owner_agent_id"),
              "ORCHESTRATOR", "TASK_UPDATED", task["status"], task["status"],
              {"patched": [k for k in body if k != "version"]})
    return task


# -- assignment / claim ------------------------------------------------------
def assign_task(store, tenant_id, task, agent_id=None, reason=None):
    """Orchestrator-only. Task must be READY (refresh runs first).
    With no agent_id, the Assignment Engine picks the best eligible
    agent and records why. Atomic: one owner, one ACTIVE assignment."""
    refresh_readiness(store, tenant_id, task)
    if task["status"] != "READY":
        raise ApiError(422, "TASK_NOT_ASSIGNABLE",
                       "Task is not in an assignable state.",
                       {"current_status": task["status"]})
    required = task.get("required_capabilities") or []
    agents = [a for a in store.agents.values()
              if a["organization_id"] == tenant_id]
    ranked = _assignment.rank_agents(
        agents, required, _running_counts(store, tenant_id))
    if not ranked:
        raise ApiError(422, "TASK_NOT_ASSIGNABLE",
                       "No eligible agent is available for this task.",
                       {"required_capabilities": required})
    if agent_id is not None:
        pick = next((r for r in ranked if r["agent_id"] == agent_id), None)
        if pick is None:
            raise ApiError(422, "TASK_NOT_ASSIGNABLE",
                           "The requested agent is not eligible for this task.",
                           {"agent_id": agent_id,
                            "eligible": [r["agent_code"] for r in ranked]})
    else:
        pick = ranked[0]
    agent = store.agents[pick["agent_id"]]
    for rec in store.task_assignments:
        if (rec["task_id"] == task["id"] and rec["status"] == "ACTIVE"):
            rec["status"] = "SUPERSEDED"
    assignment = {"id": new_id(), "organization_id": tenant_id,
                  "task_id": task["id"], "agent_id": agent["id"],
                  "agent_code": agent["agent_code"],
                  "score": pick["score"], "reason": pick["reason"],
                  "components": pick["components"],
                  "status": "ACTIVE", "assigned_at": utcnow(),
                  "decided_by": "orchestrator"}
    store.task_assignments.append(assignment)
    task["owner_agent_id"] = agent["id"]
    task["lease_until"] = _iso(_now_dt() + LEASE)  # ACK deadline
    _transition(store, task, "ASSIGNED", "ORCHESTRATOR", "TASK_ASSIGNED",
                agent["id"], {"agent_code": agent["agent_code"],
                              "score": pick["score"], "reason": pick["reason"],
                              "assignment_id": assignment["id"],
                              "requested_reason": reason})
    return task, assignment


def claim_task(store, tenant_id, task, agent_code, version=None):
    """Atomic claim by the named owner only. A second claim — by
    anyone — is 409 ALREADY_CLAIMED."""
    if task["status"] == "IN_PROGRESS":
        raise ApiError(409, "ALREADY_CLAIMED",
                       "Task has already been claimed and started.",
                       {"current_status": task["status"]})
    if task["status"] != "ASSIGNED":
        raise ApiError(409, "ALREADY_CLAIMED",
                       "Task is not in a claimable state.",
                       {"current_status": task["status"]})
    owner = store.agents.get(task.get("owner_agent_id") or "")
    if owner is None or owner["agent_code"] != agent_code:
        raise ApiError(403, "FORBIDDEN",
                       "Only the assigned owner may claim this task.",
                       {"assigned_to": owner["agent_code"] if owner else None,
                        "claimed_by": agent_code})
    _check_version(task, version)
    task["lease_until"] = _iso(_now_dt() + LEASE)
    task["last_heartbeat_at"] = utcnow()
    _transition(store, task, "IN_PROGRESS", "AGENT", "TASK_CLAIMED",
                owner["id"], {"agent_code": agent_code})
    _refresh_agent_status(store, owner["id"])
    return task


def release_task(store, tenant_id, task):
    """Orchestrator releases an ASSIGNED task back to READY (e.g. the
    owner is unavailable). The assignment is superseded."""
    if task["status"] != "ASSIGNED":
        raise ApiError(400, "INVALID_STATE_TRANSITION",
                       "Only an ASSIGNED task can be released.",
                       {"current_status": task["status"]})
    owner_id = task.get("owner_agent_id")
    for rec in store.task_assignments:
        if rec["task_id"] == task["id"] and rec["status"] == "ACTIVE":
            rec["status"] = "SUPERSEDED"
    task["owner_agent_id"] = None
    task["lease_until"] = None
    _transition(store, task, "READY", "ORCHESTRATOR", "TASK_RELEASED",
                owner_id, {"reason": "released by orchestrator"})
    if owner_id:
        _refresh_agent_status(store, owner_id)
    return task


# -- heartbeat / lease sweep ---------------------------------------------------
def task_heartbeat(store, tenant_id, task, agent_code, note=None):
    if task["status"] != "IN_PROGRESS":
        raise ApiError(400, "INVALID_STATE_TRANSITION",
                       "Heartbeat requires a running task.",
                       {"current_status": task["status"]})
    owner = store.agents.get(task.get("owner_agent_id") or "")
    if owner is None or owner["agent_code"] != agent_code:
        raise ApiError(403, "FORBIDDEN",
                       "Only the task owner may send its heartbeat.",
                       {"assigned_to": owner["agent_code"] if owner else None})
    now = _now_dt()
    task["lease_until"] = _iso(now + LEASE)
    task["last_heartbeat_at"] = _iso(now)
    owner["last_seen_at"] = _iso(now)
    owner["updated_at"] = _iso(now)
    log_event(store, tenant_id, task["id"], owner["id"], "AGENT",
              "TASK_HEARTBEAT", "IN_PROGRESS", "IN_PROGRESS",
              {"note": note, "lease_until": task["lease_until"]})
    return task


def sweep_stale_leases(store, tenant_id, now=None):
    """Stale IN_PROGRESS (lease past, no heartbeat) -> BLOCKED with a
    recorded event; attempt counter rises. At max_attempts the task
    stays BLOCKED with an escalation note for human review — it never
    fails silently and never auto-completes. Stale ASSIGNED (no ACK
    before the lease) -> READY, assignment superseded."""
    now = now or _now_dt()
    swept = []
    for task in list(store.tasks.values()):
        if task["organization_id"] != tenant_id:
            continue
        lease = _parse_dt(task.get("lease_until"))
        if lease is None or lease > now:
            continue
        if task["status"] == "IN_PROGRESS":
            owner_id = task.get("owner_agent_id")
            task["attempt_count"] += 1
            escalated = task["attempt_count"] >= task["max_attempts"]
            _transition(store, task, "BLOCKED", "SYSTEM", "TASK_STALE",
                        owner_id,
                        {"blocker_type": "lease_expired",
                         "reason": "No heartbeat within the 15-minute lease.",
                         "attempt_count": task["attempt_count"],
                         "max_attempts": task["max_attempts"],
                         "escalated_to_human": escalated})
            task["lease_until"] = None
            if owner_id:
                _refresh_agent_status(store, owner_id)
            swept.append({"task_id": task["id"], "from": "IN_PROGRESS",
                          "to": "BLOCKED", "escalated": escalated})
        elif task["status"] == "ASSIGNED":
            owner_id = task.get("owner_agent_id")
            for rec in store.task_assignments:
                if rec["task_id"] == task["id"] and rec["status"] == "ACTIVE":
                    rec["status"] = "SUPERSEDED"
            task["owner_agent_id"] = None
            task["lease_until"] = None
            _transition(store, task, "READY", "SYSTEM", "TASK_ACK_TIMEOUT",
                        owner_id,
                        {"reason": "Assigned agent did not claim before the lease expired."})
            if owner_id:
                _refresh_agent_status(store, owner_id)
            swept.append({"task_id": task["id"], "from": "ASSIGNED",
                          "to": "READY", "escalated": False})
    return swept


# -- complete / QA review ------------------------------------------------------
def complete_task(store, tenant_id, task, agent_code, result_ref,
                  result_summary, evidence):
    if task["status"] != "IN_PROGRESS":
        raise ApiError(400, "INVALID_STATE_TRANSITION",
                       "Only a running task can be submitted for review.",
                       {"current_status": task["status"]})
    owner = store.agents.get(task.get("owner_agent_id") or "")
    if owner is None or owner["agent_code"] != agent_code:
        raise ApiError(403, "FORBIDDEN",
                       "Only the task owner may submit its result.",
                       {"assigned_to": owner["agent_code"] if owner else None})
    open_children = [t for t in store.tasks.values()
                     if t.get("parent_task_id") == task["id"]
                     and t["organization_id"] == tenant_id
                     and t["status"] not in ("DONE", "CANCELLED")]
    if open_children:
        raise ApiError(422, "TASK_HAS_OPEN_SUBTASKS",
                       "A parent task cannot be submitted while subtasks are open.",
                       {"open_subtasks": [t["id"] for t in open_children]})
    task["result_ref"] = result_ref
    task["result_summary"] = result_summary
    task["evidence"] = evidence or []
    task["lease_until"] = None
    _transition(store, task, "IN_QA_REVIEW", "AGENT", "TASK_COMPLETED",
                owner["id"], {"result_ref": result_ref,
                              "result_summary": result_summary,
                              "evidence": evidence or []})
    _refresh_agent_status(store, owner["id"])
    return task


def review_task(store, tenant_id, task, reviewer_code, verdict, notes):
    """QA verdict only. QA never modifies the output and never closes
    a task. APPROVED -> AWAITING_APPROVAL + approval record.
    REWORK -> REWORK with notes."""
    if reviewer_code != QA_AGENT_CODE:
        raise ApiError(403, "FORBIDDEN",
                       "Only Muse QA (AGT-006) may review a task.",
                       {"reviewer": reviewer_code})
    if task["status"] != "IN_QA_REVIEW":
        raise ApiError(400, "INVALID_STATE_TRANSITION",
                       "Only a task in QA review can receive a verdict.",
                       {"current_status": task["status"]})
    owner = store.agents.get(task.get("owner_agent_id") or "")
    if owner is not None and owner["agent_code"] == QA_AGENT_CODE:
        raise ApiError(403, "FORBIDDEN",
                       "QA cannot review work it participated in.")
    verdict = (verdict or "").upper()
    if verdict not in ("APPROVED", "REWORK"):
        raise ApiError(400, "VALIDATION_ERROR",
                       "verdict must be APPROVED or REWORK.",
                       {"verdict": verdict})
    qa_id = next(a["id"] for a in store.agents.values()
                 if a["agent_code"] == QA_AGENT_CODE)
    if verdict == "APPROVED":
        if owner is not None:
            owner["tasks_completed"] = owner.get("tasks_completed", 0) + 1
            owner["quality_score"] = round(
                min(1.0, owner.get("quality_score", 0.8) + 0.02), 4)
        approval = {"id": new_id(), "organization_id": tenant_id,
                    "task_id": task["id"], "action": "close_task",
                    "target_resource": f"task:{task['id']}",
                    "governance_level": task["governance_level"],
                    "requested_by": owner["agent_code"] if owner else "orchestrator",
                    "qa_verdict": "APPROVED", "status": "PENDING",
                    "decided_by": None, "decided_at": None,
                    "note": notes,
                    "expires_at": _iso(_now_dt() + timedelta(hours=APPROVAL_EXPIRY_HOURS)),
                    "created_at": utcnow()}
        store.approvals[approval["id"]] = approval
        _transition(store, task, "AWAITING_APPROVAL", "AGENT", "TASK_REVIEW",
                    qa_id,
                    {"verdict": "APPROVED", "approval_id": approval["id"],
                     "notes": notes})
        return task, approval
    if owner is not None:
        owner["tasks_reworked"] = owner.get("tasks_reworked", 0) + 1
        owner["quality_score"] = round(
            max(0.0, owner.get("quality_score", 0.8) - 0.05), 4)
    _transition(store, task, "REWORK", "AGENT", "TASK_REVIEW", qa_id,
                {"verdict": "REWORK", "notes": notes})
    return task, None


# -- generic events (the single state-change path, SPEC-1.0 S4) ---------------
def record_event(store, tenant_id, task, event_type, actor_type,
                 actor_agent_code=None, payload=None, idempotency_key=None):
    """Supported events: TASK_PROGRESS (heartbeat-like note, stays),
    TASK_BLOCKED (-> BLOCKED), TASK_UNBLOCKED (BLOCKED -> ASSIGNED),
    TASK_RESUMED (REWORK -> IN_PROGRESS, owner only),
    TASK_CANCELLED (-> CANCELLED, Mohamed only)."""
    payload = payload or {}
    agent = None
    if actor_agent_code:
        agent = next((a for a in store.agents.values()
                      if a["agent_code"] == actor_agent_code
                      and a["organization_id"] == tenant_id), None)
    if event_type == "TASK_PROGRESS":
        if task["status"] != "IN_PROGRESS":
            raise ApiError(400, "INVALID_STATE_TRANSITION",
                           "Progress requires a running task.",
                           {"current_status": task["status"]})
        if agent is None or agent["id"] != task.get("owner_agent_id"):
            raise ApiError(403, "FORBIDDEN",
                           "Only the task owner may report progress.")
        task["lease_until"] = _iso(_now_dt() + LEASE)
        task["last_heartbeat_at"] = utcnow()
        return log_event(store, tenant_id, task["id"], agent["id"],
                         "AGENT", "TASK_PROGRESS", "IN_PROGRESS",
                         "IN_PROGRESS", payload, idempotency_key)
    if event_type == "TASK_BLOCKED":
        if task["status"] not in ("ASSIGNED", "IN_PROGRESS", "REWORK"):
            raise ApiError(400, "INVALID_STATE_TRANSITION",
                           "Only an active task can be blocked.",
                           {"current_status": task["status"]})
        if not payload.get("blocker_type") or not payload.get("reason"):
            raise ApiError(400, "VALIDATION_ERROR",
                           "A blocker needs blocker_type and reason.",
                           {})
        return _transition(store, task, "BLOCKED", actor_type, "TASK_BLOCKED",
                           agent["id"] if agent else None, payload,
                           idempotency_key)
    if event_type == "TASK_UNBLOCKED":
        if task["status"] != "BLOCKED":
            raise ApiError(400, "INVALID_STATE_TRANSITION",
                           "Only a blocked task can be unblocked.",
                           {"current_status": task["status"]})
        return _transition(store, task, "ASSIGNED", actor_type,
                           "TASK_UNBLOCKED", agent["id"] if agent else None,
                           payload, idempotency_key)
    if event_type == "TASK_RESUMED":
        if task["status"] != "REWORK":
            raise ApiError(400, "INVALID_STATE_TRANSITION",
                           "Only a rework task can be resumed.",
                           {"current_status": task["status"]})
        if agent is None or agent["id"] != task.get("owner_agent_id"):
            raise ApiError(403, "FORBIDDEN",
                           "Only the task owner may resume rework.")
        task["lease_until"] = _iso(_now_dt() + LEASE)
        task["last_heartbeat_at"] = utcnow()
        return _transition(store, task, "IN_PROGRESS", "AGENT",
                           "TASK_RESUMED", agent["id"], payload,
                           idempotency_key)
    if event_type == "TASK_CANCELLED":
        human = payload.get("decided_by")
        if human != ONLY_APPROVER:
            raise ApiError(403, "FORBIDDEN",
                           "Only Mohamed may cancel a task.",
                           {"decided_by": human})
        if task["status"] in ("DONE", "CANCELLED"):
            raise ApiError(400, "INVALID_STATE_TRANSITION",
                           "A terminal task cannot be cancelled.",
                           {"current_status": task["status"]})
        owner_id = task.get("owner_agent_id")
        for rec in store.task_assignments:
            if rec["task_id"] == task["id"] and rec["status"] == "ACTIVE":
                rec["status"] = "SUPERSEDED"
        task["owner_agent_id"] = None
        task["lease_until"] = None
        result = _transition(store, task, "CANCELLED", "HUMAN",
                             "TASK_CANCELLED", None, payload, idempotency_key)
        if owner_id:
            _refresh_agent_status(store, owner_id)
        return result
    raise ApiError(400, "VALIDATION_ERROR",
                   f"Unsupported event_type: {event_type}.",
                   {"event_type": event_type})


# -- approvals -----------------------------------------------------------------
def decide_approval(store, tenant_id, approval, decision, decided_by, note=None):
    """Mohamed ONLY. Hermes — or any agent, or any other human — is
    never an approver: any other decided_by is 403. Approvals are
    single-use and scoped to one action/resource; a decided or expired
    approval can never be reused."""
    if (decided_by or "").strip().lower() != ONLY_APPROVER:
        raise ApiError(403, "APPROVER_NOT_AUTHORIZED",
                       "Only Mohamed may decide an approval. Hermes and "
                       "every other agent act only through Mohamed and "
                       "never approve on their own.",
                       {"decided_by": decided_by})
    if approval["status"] != "PENDING":
        raise ApiError(409, "APPROVAL_ALREADY_DECIDED",
                       "This approval has already been decided and cannot be reused.",
                       {"status": approval["status"]})
    if approval.get("expires_at") and _parse_dt(approval["expires_at"]) <= _now_dt():
        approval["status"] = "EXPIRED"
        raise ApiError(422, "APPROVAL_EXPIRED",
                       "This approval expired before a decision was made.",
                       {"expires_at": approval["expires_at"]})
    decision = (decision or "").upper()
    if decision not in ("APPROVE", "REJECT"):
        raise ApiError(400, "VALIDATION_ERROR",
                       "decision must be APPROVE or REJECT.",
                       {"decision": decision})
    task = store.tasks.get(approval.get("task_id") or "")
    approval["decided_by"] = ONLY_APPROVER
    approval["decided_at"] = utcnow()
    if note:
        approval["note"] = note
    if decision == "APPROVE":
        approval["status"] = "APPROVED"
        if task is not None and task["status"] == "AWAITING_APPROVAL":
            _transition(store, task, "DONE", "HUMAN", "TASK_DONE", None,
                        {"approval_id": approval["id"],
                         "decided_by": ONLY_APPROVER})
            owner_id = task.get("owner_agent_id")
            if owner_id:
                _refresh_agent_status(store, owner_id)
        log_event(store, tenant_id, approval.get("task_id"), None, "HUMAN",
                  "APPROVAL_GRANTED", None, None,
                  {"approval_id": approval["id"], "decided_by": ONLY_APPROVER})
    else:
        approval["status"] = "REJECTED"
        if task is not None and task["status"] == "AWAITING_APPROVAL":
            _transition(store, task, "REWORK", "HUMAN", "TASK_REWORK", None,
                        {"approval_id": approval["id"],
                         "decided_by": ONLY_APPROVER, "note": note})
        log_event(store, tenant_id, approval.get("task_id"), None, "HUMAN",
                  "APPROVAL_REJECTED", None, None,
                  {"approval_id": approval["id"], "decided_by": ONLY_APPROVER})
    return approval


# -- queue / reports -------------------------------------------------------------
def queue(store, tenant_id):
    refresh_all_readiness(store, tenant_id)
    ready = [t for t in store.tasks.values()
             if t["organization_id"] == tenant_id and t["status"] == "READY"]
    ready.sort(key=lambda t: (t["priority"], t["created_at"]))
    return ready


def operations_report(store, tenant_id):
    tasks = [t for t in store.tasks.values()
             if t["organization_id"] == tenant_id]
    by_status = {s: 0 for s in _states.STATES}
    for t in tasks:
        by_status[t["status"]] = by_status.get(t["status"], 0) + 1
    per_agent = {}
    for t in tasks:
        code = None
        if t.get("owner_agent_id"):
            agent = store.agents.get(t["owner_agent_id"])
            code = agent["agent_code"] if agent else None
        if code:
            per_agent.setdefault(code, {"assigned": 0, "running": 0, "done": 0})
            if t["status"] in ("ASSIGNED", "BLOCKED", "IN_QA_REVIEW",
                               "AWAITING_APPROVAL", "REWORK"):
                per_agent[code]["assigned"] += 1
            if t["status"] == "IN_PROGRESS":
                per_agent[code]["running"] += 1
            if t["status"] == "DONE":
                per_agent[code]["done"] += 1
    blocked = [{"id": t["id"], "title": t["title"],
                "owner": (store.agents.get(t["owner_agent_id"] or "") or {}).get("agent_code"),
                "attempt_count": t["attempt_count"],
                "max_attempts": t["max_attempts"]}
               for t in tasks if t["status"] == "BLOCKED"]
    pending = [a for a in store.approvals.values()
               if a["organization_id"] == tenant_id and a["status"] == "PENDING"]
    stale = [t["id"] for t in tasks
             if t["status"] == "IN_PROGRESS" and t.get("lease_until")
             and _parse_dt(t["lease_until"]) <= _now_dt()]
    return {"tasks_total": len(tasks), "by_status": by_status,
            "per_agent": per_agent, "blocked": blocked,
            "pending_approvals": len(pending),
            "pending_approval_ids": [a["id"] for a in pending],
            "stale_running": stale}
