"""Policy Engine unit tests (Phase 5, SPEC-1.0 S3).

Matrix for all 6 agents x allowed/forbidden actions, deny-by-
default for unknown actions, sensitive operations denied for
every agent, governance-level approval gates, and consistency
between the engine matrix and the registry data (forbidden
tokens and boolean flags always win).
"""

import importlib.util
import pathlib

from apps.api.store import Store
from tests.conftest import SEED_ORG_ID

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
ENGINE_PATH = REPO_ROOT / "core" / "policy-engine" / "engine.py"
SERVICE_PATH = REPO_ROOT / "core" / "task-engine" / "service.py"
REGISTRY_PATH = REPO_ROOT / "core" / "agent-manager" / "registry.py"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


engine = _load("policy_engine_unit", ENGINE_PATH)
svc = _load("task_engine_service_policy", SERVICE_PATH)
registry = _load("agent_registry_unit", REGISTRY_PATH)

AGENTS = ["AGT-001", "AGT-002", "AGT-003", "AGT-004", "AGT-005", "AGT-006"]


def _store():
    return Store()


def _task(level=1, task_id="task-1"):
    return {"id": task_id, "governance_level": level}


def _execution_approval(store, task_id, level=1, qa_verdict=None,
                        decide=True):
    """A PENDING execution approval, optionally decided APPROVED
    by Mohamed (via the Phase 2 decide path)."""
    row = engine.approvals.create_approval(
        store, SEED_ORG_ID, action="execute_task",
        target_resource=f"task:{task_id}", task_id=task_id,
        governance_level=level, requested_by="ORCHESTRATOR",
        qa_verdict=qa_verdict)
    if decide:
        svc.decide_approval(store, SEED_ORG_ID, row, "APPROVE", "mohamed")
    return row


def test_matrix_all_agents_allowed_and_forbidden():
    store = _store()
    for code in AGENTS:
        allowed = engine.AGENT_ACTIONS[code]
        for action in sorted(engine.KNOWN_ACTIONS):
            decision = engine.check(store, SEED_ORG_ID, code, action)
            if action in allowed:
                assert decision.allow, (code, action, decision.reason)
            else:
                assert not decision.allow, (code, action)
                assert decision.code in ("POLICY_DENIED",
                                         "SENSITIVE_OPERATION"), decision
    # Spot checks on the shape of the matrix.
    assert engine.check(store, SEED_ORG_ID, "AGT-001",
                        "claim_task").allow is False
    assert engine.check(store, SEED_ORG_ID, "AGT-001",
                        "execute_task").allow is False
    assert engine.check(store, SEED_ORG_ID, "AGT-001",
                        "assign_task").allow is False
    assert engine.check(store, SEED_ORG_ID, "AGT-001",
                        "create_task").allow is True
    assert engine.check(store, SEED_ORG_ID, "AGT-006",
                        "review_task").allow is True
    assert engine.check(store, SEED_ORG_ID, "AGT-006",
                        "claim_task").allow is False
    assert engine.check(store, SEED_ORG_ID, "AGT-006",
                        "submit_task").allow is False
    assert engine.check(store, SEED_ORG_ID, "AGT-006",
                        "decide_approval").allow is False
    assert engine.check(store, SEED_ORG_ID, "AGT-002",
                        "review_task").allow is False
    assert engine.check(store, SEED_ORG_ID, "AGT-002",
                        "claim_task").allow is True
    assert engine.check(store, SEED_ORG_ID, "AGT-002",
                        "execute_task").allow is True
    assert engine.check(store, SEED_ORG_ID, "AGT-002",
                        "submit_task").allow is True


def test_admin_and_qa_never_execute():
    store = _store()
    for code in ("AGT-001", "AGT-006"):
        for action in ("claim_task", "execute_task", "submit_task"):
            decision = engine.check(store, SEED_ORG_ID, code, action)
            assert not decision.allow, (code, action)
            assert decision.code == "POLICY_DENIED", decision


def test_sensitive_ops_denied_for_every_agent_and_orchestrator():
    store = _store()
    actors = AGENTS + ["ORCHESTRATOR", "HUMAN:mohamed"]
    for action in sorted(engine.SENSITIVE_ACTIONS):
        for actor in actors:
            decision = engine.check(store, SEED_ORG_ID, actor, action)
            assert not decision.allow, (actor, action)
            assert decision.code == "SENSITIVE_OPERATION", decision


def test_deny_by_default_for_unknown_actions():
    store = _store()
    for actor in AGENTS + ["ORCHESTRATOR", "HUMAN:mohamed"]:
        decision = engine.check(store, SEED_ORG_ID, actor, "teleport")
        assert not decision.allow, actor
        assert decision.code == "UNKNOWN_ACTION", decision
        decision = engine.check(store, SEED_ORG_ID, actor, "deploy")
        assert decision.code == "SENSITIVE_OPERATION", decision


def test_unknown_agent_unavailable_and_non_mohamed_human():
    store = _store()
    decision = engine.check(store, SEED_ORG_ID, "AGT-999", "read_task")
    assert not decision.allow
    assert decision.code == "UNKNOWN_AGENT"
    decision = engine.check(store, SEED_ORG_ID, "NONE", "read_task")
    assert decision.code == "UNKNOWN_ACTOR"
    decision = engine.check(store, SEED_ORG_ID, "HUMAN:hermes", "read_task")
    assert not decision.allow
    assert decision.code == "APPROVER_NOT_AUTHORIZED"
    decision = engine.check(store, SEED_ORG_ID, "HUMAN:AGT-001",
                            "read_task")
    assert decision.code == "APPROVER_NOT_AUTHORIZED"
    agent = next(a for a in store.agents.values()
                 if a["agent_code"] == "AGT-002")
    agent["operational_status"] = "UNAVAILABLE"
    decision = engine.check(store, SEED_ORG_ID, "AGT-002", "claim_task")
    assert not decision.allow
    assert decision.code == "AGENT_UNAVAILABLE"


def test_orchestrator_and_human_matrix():
    store = _store()
    assert engine.check(store, SEED_ORG_ID, "ORCHESTRATOR",
                        "assign_task").allow is True
    assert engine.check(store, SEED_ORG_ID, "ORCHESTRATOR",
                        "create_task").allow is True
    assert engine.check(store, SEED_ORG_ID, "ORCHESTRATOR",
                        "claim_task").allow is False
    assert engine.check(store, SEED_ORG_ID, "ORCHESTRATOR",
                        "review_task").allow is False
    assert engine.check(store, SEED_ORG_ID, "ORCHESTRATOR",
                        "decide_approval").allow is False
    assert engine.check(store, SEED_ORG_ID, "HUMAN:mohamed",
                        "cancel_task").allow is True
    assert engine.check(store, SEED_ORG_ID, "HUMAN:mohamed",
                        "decide_approval").allow is True
    assert engine.check(store, SEED_ORG_ID, "HUMAN:mohamed",
                        "claim_task").allow is False
    assert engine.check(store, SEED_ORG_ID, "HUMAN:mohamed",
                        "execute_task").allow is False


def test_engine_matrix_consistent_with_registry():
    """No allow-listed action contradicts a registry forbidden
    token or a False boolean flag. The registry is the readable
    source; the engine matrix mirrors SPEC-1.0 S3."""
    by_code = {a["agent_code"]: a for a in registry.AGENTS}
    for code, allowed in engine.AGENT_ACTIONS.items():
        agent = by_code[code]
        perms = agent["permissions"]
        if not perms.get("can_execute", False):
            assert not (allowed & {"claim_task", "execute_task",
                                   "submit_task"}), code
        if not perms.get("can_approve", False):
            assert "decide_approval" not in allowed, code
        if perms.get("close_tasks") is False:
            assert "decide_approval" not in allowed, code
        for token in perms.get("forbidden") or []:
            banned = engine.FORBIDDEN_TOKENS.get(token, set())
            assert not (banned & allowed), (code, token, banned & allowed)
    # Every registry agent is in the matrix, and vice versa.
    assert set(engine.AGENT_ACTIONS) == set(by_code)


def test_level1_claim_needs_no_approval():
    store = _store()
    decision = engine.check(store, SEED_ORG_ID, "AGT-002", "claim_task",
                            task=_task(level=1))
    assert decision.allow is True
    assert decision.level == 1


def test_level2_claim_requires_approval():
    store = _store()
    task = _task(level=2)
    decision = engine.check(store, SEED_ORG_ID, "AGT-002", "claim_task",
                            task=task)
    assert not decision.allow
    assert decision.code == "APPROVAL_REQUIRED"
    # A PENDING approval authorises nothing.
    pending = _execution_approval(store, "task-1", level=2, decide=False)
    decision = engine.check(store, SEED_ORG_ID, "AGT-002", "claim_task",
                            task=task, approval_id=pending["id"])
    assert not decision.allow
    assert decision.code == "APPROVAL_NOT_APPROVED"
    # A decided Mohamed approval authorises exactly this task.
    approved = _execution_approval(store, "task-1", level=2)
    decision = engine.check(store, SEED_ORG_ID, "AGT-002", "claim_task",
                            task=task, approval_id=approved["id"])
    assert decision.allow is True
    assert decision.approval_id == approved["id"]


def test_level2_claim_wrong_resource_denied():
    store = _store()
    approved = _execution_approval(store, "task-1", level=2)
    decision = engine.check(store, SEED_ORG_ID, "AGT-002", "claim_task",
                            task=_task(level=2, task_id="task-2"),
                            approval_id=approved["id"])
    assert not decision.allow
    assert decision.code == "APPROVAL_SCOPE_MISMATCH"


def test_level3_claim_needs_qa_verdict_on_approval():
    store = _store()
    task = _task(level=3)
    approved = _execution_approval(store, "task-1", level=3)
    decision = engine.check(store, SEED_ORG_ID, "AGT-002", "claim_task",
                            task=task, approval_id=approved["id"])
    assert not decision.allow
    assert decision.code == "APPROVAL_QA_REQUIRED"
    with_qa = _execution_approval(store, "task-1", level=3,
                                  qa_verdict="APPROVED")
    decision = engine.check(store, SEED_ORG_ID, "AGT-002", "claim_task",
                            task=task, approval_id=with_qa["id"])
    assert decision.allow is True


def test_expired_approval_denied_and_marked():
    store = _store()
    approved = _execution_approval(store, "task-1", level=2)
    approved["expires_at"] = "2020-01-01T00:00:00Z"
    decision = engine.check(store, SEED_ORG_ID, "AGT-002", "claim_task",
                            task=_task(level=2),
                            approval_id=approved["id"])
    assert not decision.allow
    assert decision.code == "APPROVAL_EXPIRED"
    assert approved["status"] == "EXPIRED"


def test_consumed_approval_reuse_denied():
    store = _store()
    approved = _execution_approval(store, "task-1", level=2)
    consumed = engine.approvals.consume_approval(
        store, SEED_ORG_ID, approved["id"], "execute_task", "task:task-1")
    assert consumed["status"] == "CONSUMED"
    decision = engine.check(store, SEED_ORG_ID, "AGT-002", "claim_task",
                            task=_task(level=2),
                            approval_id=approved["id"])
    assert not decision.allow
    assert decision.code == "APPROVAL_ALREADY_USED"


def test_unknown_approval_id_denied():
    store = _store()
    decision = engine.check(store, SEED_ORG_ID, "AGT-002", "claim_task",
                            task=_task(level=2),
                            approval_id="00000000-0000-4000-8000-000000000000")
    assert not decision.allow
    assert decision.code == "APPROVAL_NOT_FOUND"
