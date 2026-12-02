"""Policy Engine — Phase 5 (SPEC-1.0 S3).

Enforces the per-agent allowed/forbidden matrix that was DATA ONLY
in core/agent-manager/registry.py through Phase 4. The engine is
the single place that answers "may this actor do this action on
this task, right now".

Actors are strings: "ORCHESTRATOR", "HUMAN:mohamed", "AGT-00N".
The only human actor is Mohamed — any other HUMAN:<name> is
denied (Hermes is never an approver and never acts as a human).

Canonical actions (the closed vocabulary the endpoints and ACCP
use; registry permission tokens are the human-readable source and
the matrix below mirrors SPEC-1.0 S3):
- create_task (propose), assign_task, release_task, claim_task,
  execute_task, submit_task, review_task, request_approval,
  request_review, report_blocked, unblock_task, handoff,
  read_task, heartbeat, send_accp, sweep, patch_task,
  cancel_task, decide_approval.

Checks, in order (design note phase5-policy.md):
1. Actor exists and, for agents, is not UNAVAILABLE.
2. Action is known; sensitive actions are denied for every agent
   (and for the Orchestrator); the action must be in the actor's
   allow set, must not collide with the registry `forbidden`
   tokens, and must not contradict the boolean flags
   (can_execute / can_approve / close_tasks).
3. Governance level of the task: level 1 needs nothing; level 2
   and 3 require a recorded Mohamed approval before execution
   starts (claim). Level 3 additionally requires that approval to
   carry a QA verdict of APPROVED.
4. Sensitive-operation list (see approvals.SENSITIVE_ACTIONS).
5. Approval present and valid (scoped to exactly the recorded
   action on exactly the recorded resource, unexpired, unused).

Deny-by-default: anything not explicitly allowed is denied.
check() never raises — it returns a Decision. enforce() logs the
decision (allow AND deny) to the audit trail and raises ApiError
403 on deny. Approval consumption is NOT done here: the caller
consumes the execution approval AFTER the state change succeeds,
so a failed claim never burns an approval (see approvals.py).

Two single-use mechanisms exist side by side (documented in
approvals.py): close approvals are single-use by decision
(Phase 2, 409 on reuse); execution approvals are single-use by
consumption (Phase 5, 403 APPROVAL_ALREADY_USED on reuse).

Deliberately NOT here: no second approver, no approver group, no
delegation to Hermes or any agent, no runtime policy change, no
"admin override" path. Policy changes are code + human review.
"""

from __future__ import annotations

import importlib.util
import pathlib

from apps.api.errors import ApiError

_HERE = pathlib.Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parents[1]


def _load(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


approvals = _load("policy_engine_approvals", _HERE / "approvals.py")
audit = _load("policy_engine_audit", _REPO_ROOT / "security" / "audit" / "audit.py")

ONLY_APPROVER = "mohamed"
ORCHESTRATOR = "ORCHESTRATOR"
SENSITIVE_ACTIONS = approvals.SENSITIVE_ACTIONS

# Actions that start an execution run and therefore need a
# recorded Mohamed approval on governance level 2/3 tasks.
EXECUTION_GATE_ACTIONS = {"claim_task"}

KNOWN_ACTIONS = {
    "create_task", "assign_task", "release_task", "claim_task",
    "execute_task", "submit_task", "review_task", "request_approval",
    "request_review", "report_blocked", "unblock_task", "handoff",
    "read_task", "heartbeat", "send_accp", "sweep", "patch_task",
    "cancel_task", "decide_approval",
}

# SPEC-1.0 S3 matrix, encoded. AGT-001 (Admin) proposes and drafts,
# never executes or assigns. AGT-002..005 execute work they own.
# AGT-006 (QA) reviews and asks for evidence, never executes,
# never closes a task, never approves a sensitive operation.
AGENT_ACTIONS: dict[str, set[str]] = {
    "AGT-001": {"create_task", "read_task", "request_approval",
                "heartbeat", "send_accp", "report_blocked"},
    "AGT-002": {"claim_task", "execute_task", "submit_task", "read_task",
                "heartbeat", "send_accp", "report_blocked", "unblock_task",
                "request_review", "handoff"},
    "AGT-003": {"claim_task", "execute_task", "submit_task", "read_task",
                "heartbeat", "send_accp", "report_blocked", "unblock_task",
                "request_review", "handoff"},
    "AGT-004": {"claim_task", "execute_task", "submit_task", "read_task",
                "heartbeat", "send_accp", "report_blocked", "unblock_task",
                "request_review", "handoff"},
    "AGT-005": {"claim_task", "execute_task", "submit_task", "read_task",
                "heartbeat", "send_accp", "report_blocked", "unblock_task",
                "request_review", "handoff"},
    "AGT-006": {"review_task", "read_task", "request_approval",
                "heartbeat", "send_accp", "report_blocked"},
}

ORCHESTRATOR_ACTIONS = {
    "create_task", "assign_task", "release_task", "patch_task",
    "request_approval", "request_review", "report_blocked",
    "unblock_task", "handoff", "read_task", "heartbeat", "send_accp",
    "sweep",
}

# Mohamed, the only human actor: cancel, decide approvals, ask for
# approvals, read. He never claims or executes agent work.
HUMAN_ACTIONS = {
    "cancel_task", "decide_approval", "request_approval", "read_task",
    "patch_task", "send_accp", "report_blocked",
}

# Registry `forbidden` tokens mapped onto canonical actions, for
# the defence-in-depth cross-check (a forbidden token always wins
# over the matrix above). Tokens with no canonical equivalent
# (e.g. work_on_unassigned_project, review_work_it_participated_in)
# are enforced by ownership / the Task Engine, not here.
FORBIDDEN_TOKENS: dict[str, set[str]] = {
    "assign_tasks": {"assign_task"},
    "execute_code": {"execute_task"},
    "execute_automation": {"execute_task"},
    "approve_operations": {"decide_approval"},
    "deploy": {"deploy"},
    "deploy_to_server": {"deploy"},
    "deploy_production_without_level3_approval": {"deploy"},
    "deploy_unapproved_or_unreviewed_version": {"deploy"},
    "run_production_migration_without_approval": {"deploy"},
    "activate_workflows": {"activate"},
    "activate_any_workflow": {"activate"},
    "build_live_automation": {"activate"},
    "delete_data": {"delete"},
    "delete_data_or_tables_without_named_human_order": {"delete"},
    "pay": {"pay"},
    "change_secrets_or_permissions": {"change_secrets",
                                      "change_permissions"},
    "close_task_finally": {"decide_approval"},
    "approve_sensitive_operation_for_human": {"decide_approval"},
    "decide_assignment_or_state": {"assign_task"},
    "fix_output_itself": {"submit_task"},
    "modify_output_under_review": {"submit_task"},
}


class Decision:
    """One policy decision. A plain class (not a dataclass):
    this module is loaded via importlib without a sys.modules
    entry, and dataclasses require one."""

    def __init__(self, allow: bool, reason: str, level: int = 1,
                 code: str = "POLICY_ALLOW",
                 approval_id: str | None = None, actor: str = "",
                 action: str = "",
                 target_resource: str | None = None):
        self.allow = allow
        self.reason = reason
        self.level = level
        self.code = code
        self.approval_id = approval_id
        self.actor = actor
        self.action = action
        self.target_resource = target_resource

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return (f"Decision(allow={self.allow}, code={self.code!r}, "
                f"actor={self.actor!r}, action={self.action!r}, "
                f"reason={self.reason!r})")


def _deny(code: str, reason: str, level: int, actor: str, action: str,
          target_resource: str | None = None,
          approval_id: str | None = None) -> Decision:
    return Decision(allow=False, reason=reason, level=level, code=code,
                    approval_id=approval_id, actor=actor, action=action,
                    target_resource=target_resource)


def _allow(reason: str, level: int, actor: str, action: str,
           target_resource: str | None = None,
           approval_id: str | None = None) -> Decision:
    return Decision(allow=True, reason=reason, level=level,
                    code="POLICY_ALLOW", approval_id=approval_id,
                    actor=actor, action=action,
                    target_resource=target_resource)


def resolve_actor(role: str | None = None, agent_code: str | None = None,
                  human: str | None = None,
                  default: str | None = None) -> str:
    """Map request headers onto an actor string. Exactly one of
    role / agent / human wins, in that order. Returns "NONE" when
    nothing identifies the caller (and no default was given)."""
    if (role or "").strip().lower() == "orchestrator":
        return ORCHESTRATOR
    if agent_code:
        return agent_code.strip().upper()
    if human:
        return f"HUMAN:{human.strip().lower()}"
    return default if default is not None else "NONE"


def execution_scope(task: dict) -> tuple[str, str]:
    """The (action, target_resource) an execution approval must
    carry for this task."""
    return "execute_task", f"task:{task['id']}"


def check(store, tenant_id: str, actor: str, action: str,
          task: dict | None = None,
          approval_id: str | None = None) -> Decision:
    """Decide, never raise. See the module docstring for the check
    order. `task` may be None for actions without a task (create,
    sweep); governance checks are then skipped."""
    level = (task or {}).get("governance_level", 1) or 1
    target = f"task:{task['id']}" if task and task.get("id") else None

    # 1. Actor exists (and, for agents, is not UNAVAILABLE).
    if not actor or actor == "NONE":
        return _deny("UNKNOWN_ACTOR",
                     "No actor was identified for this request.",
                     level, actor, action, target)
    if actor.startswith("HUMAN:"):
        if actor.split(":", 1)[1] != ONLY_APPROVER:
            return _deny("APPROVER_NOT_AUTHORIZED",
                         "Only Mohamed may act as a human in this "
                         "company. Hermes and every other agent act "
                         "only through Mohamed.",
                         level, actor, action, target)
        kind = "human"
        agent = None
    elif actor == ORCHESTRATOR:
        kind = "orchestrator"
        agent = None
    elif actor.startswith("AGT-"):
        kind = "agent"
        agent = next((a for a in store.agents.values()
                      if a["agent_code"] == actor
                      and a["organization_id"] == tenant_id), None)
        if agent is None:
            return _deny("UNKNOWN_AGENT",
                         f"No registered agent {actor} in this "
                         "organization.",
                         level, actor, action, target)
        if agent.get("operational_status") == "UNAVAILABLE":
            return _deny("AGENT_UNAVAILABLE",
                         f"Agent {actor} is UNAVAILABLE (missed "
                         "heartbeat past the lease) and may not act.",
                         level, actor, action, target)
    else:
        return _deny("UNKNOWN_ACTOR",
                     f"Unrecognised actor {actor!r}.",
                     level, actor, action, target)

    # 2. Action known? Sensitive actions are denied for everyone
    #    here — no agent, and no Orchestrator, performs them.
    if action not in KNOWN_ACTIONS and action not in SENSITIVE_ACTIONS:
        return _deny("UNKNOWN_ACTION",
                     f"Unknown action {action!r}: deny by default.",
                     level, actor, action, target)
    if action in SENSITIVE_ACTIONS:
        return _deny("SENSITIVE_OPERATION",
                     f"Sensitive operation {action!r} is always "
                     "governance level 3 and always needs a recorded "
                     "Mohamed approval. No agent may perform it.",
                     level, actor, action, target)

    # 3. Allow-list for this kind of actor.
    allowed = (AGENT_ACTIONS.get(actor, set()) if kind == "agent"
               else ORCHESTRATOR_ACTIONS if kind == "orchestrator"
               else HUMAN_ACTIONS)
    if action not in allowed:
        return _deny("POLICY_DENIED",
                     f"{actor} may not perform {action!r}.",
                     level, actor, action, target)

    # 4. Registry flags + forbidden tokens (agents only): a
    #    forbidden token always wins over the matrix above.
    if kind == "agent":
        perms = agent.get("permissions") or {}
        if action in ("claim_task", "execute_task", "submit_task") \
                and not perms.get("can_execute", False):
            return _deny("POLICY_DENIED",
                         f"{actor} never executes (can_execute is "
                         "false).",
                         level, actor, action, target)
        if action == "decide_approval" \
                and not perms.get("can_approve", False):
            return _deny("POLICY_DENIED",
                         f"{actor} may never approve "
                         "(can_approve is false).",
                         level, actor, action, target)
        if action == "decide_approval" \
                and perms.get("close_tasks") is False:
            return _deny("POLICY_DENIED",
                         f"{actor} may never close a task finally.",
                         level, actor, action, target)
        for token in perms.get("forbidden") or []:
            if action in FORBIDDEN_TOKENS.get(token, set()):
                return _deny("POLICY_DENIED",
                             f"{actor} is forbidden {action!r} by "
                             f"registry token {token!r}.",
                             level, actor, action, target)

    # 5. Governance: starting execution on a level 2/3 task needs
    #    a recorded Mohamed approval for exactly this task.
    if task is not None and action in EXECUTION_GATE_ACTIONS and level >= 2:
        if not approval_id:
            return _deny("APPROVAL_REQUIRED",
                         f"Governance level {level} tasks need a "
                         "recorded Mohamed approval before execution "
                         "starts; no approval was supplied.",
                         level, actor, action, target)
        scope_action, scope_resource = execution_scope(task)
        try:
            appr = approvals.validate_for_use(
                store, tenant_id, approval_id, scope_action, scope_resource)
        except ApiError as exc:
            code = exc.code
            if exc.status == 404:
                code = "APPROVAL_NOT_FOUND"
            return _deny(code, exc.message, level, actor, action,
                         target, approval_id)
        if level >= 3 and appr.get("qa_verdict") != "APPROVED":
            return _deny("APPROVAL_QA_REQUIRED",
                         "Governance level 3 tasks need a recorded "
                         "Mohamed approval AND a QA verdict before "
                         "execution; this approval carries no APPROVED "
                         "QA verdict.",
                         level, actor, action, target, approval_id)
        return _allow(f"Execution approved for level {level} task "
                      f"(approval {approval_id}).",
                      level, actor, action, target, approval_id)

    return _allow(f"{actor} may perform {action!r}.",
                  level, actor, action, target, approval_id)


def enforce(store, tenant_id: str, actor: str, action: str,
            task: dict | None = None,
            approval_id: str | None = None,
            target_resource: str | None = None) -> Decision:
    """check() + audit + raise on deny. Every decision — allow
    AND deny — is one activity_log row (audit.log_policy_decision).
    Returns the Decision on allow."""
    decision = check(store, tenant_id, actor, action, task, approval_id)
    audit.log_policy_decision(
        store, tenant_id, actor=actor, action=action,
        target_resource=target_resource or decision.target_resource,
        task_id=task["id"] if task else None,
        governance_level=decision.level,
        decision="allow" if decision.allow else "deny",
        reason=decision.reason,
        approval_id=decision.approval_id)
    if not decision.allow:
        raise ApiError(403, decision.code, decision.reason,
                       {"actor": actor, "action": action,
                        "governance_level": decision.level,
                        "target_resource": decision.target_resource,
                        "approval_id": decision.approval_id})
    return decision


def deny_with_audit(store, tenant_id: str, actor: str, action: str,
                    task: dict | None = None, code: str = "POLICY_DENIED",
                    reason: str = "Denied by policy.",
                    target_resource: str | None = None) -> None:
    """Log a POLICY_DENY row and raise 403. For denials the engine
    itself does not produce (governance lowering, ownership)."""
    level = (task or {}).get("governance_level", 1) or 1
    audit.log_policy_decision(
        store, tenant_id, actor=actor, action=action,
        target_resource=target_resource
        or (f"task:{task['id']}" if task else None),
        task_id=task["id"] if task else None,
        governance_level=level, decision="deny", reason=reason)
    raise ApiError(403, code, reason,
                   {"actor": actor, "action": action,
                    "governance_level": level})
