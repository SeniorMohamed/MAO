"""Execution Manager — Phase 3 (SPEC-1.0).

Runs a provider adapter for a task's owner agent only, inside the
lease. The adapter's output is evidence, not a state change: this
module never moves a task to IN_QA_REVIEW or DONE — the owner still
submits via the Task Engine and QA still gates.

Rules:
- Task must be IN_PROGRESS and the caller must be the named owner
  (403 otherwise). Execution outside the lease is refused with 409
  LEASE_EXPIRED; the stale-lease sweep owns expiry.
- Provider defaults to the owner agent's recorded provider. An
  explicit provider is allowed only when it equals the task's
  `fallback_provider` — set by the Orchestrator only. No silent
  substitution ever happens.
- Capability mismatch -> task BLOCKED with a recorded event
  (blocker_type `capability_mismatch`), attempt counter untouched:
  the adapter never ran.
- Adapter timeout / adapter error -> attempt counter rises, task
  BLOCKED with a recorded event (blocker_type `adapter_timeout` /
  `adapter_error`); at max_attempts an escalation note is recorded
  for human review. Failure is an event, never silent.
- Success -> adapter output is attached as evidence on the task
  (result_ref / result_summary / evidence, plus the full result
  under `adapter_result`), an ADAPTER_EXECUTED event is logged, and
  the lease is refreshed exactly as a heartbeat refreshes it.
"""

import importlib.util
import pathlib
from datetime import datetime, timezone

from apps.api.errors import ApiError
from core.adapters.base import ADAPTER_TIMEOUT_MS, AdapterResult
from core.adapters.errors import (AdapterError, AdapterTimeout,
                                  CapabilityMismatch, UnknownProvider)
from core.adapters.registry import default_registry

_SERVICE_PATH = (pathlib.Path(__file__).resolve().parents[2]
                 / "core" / "task-engine" / "service.py")


def _load_service():
    spec = importlib.util.spec_from_file_location("task_engine_service",
                                                  _SERVICE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


svc = _load_service()


def _parse_dt(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _block_task(store, tenant_id, task, agent_code, blocker_type, reason,
                extra=None):
    """Move an IN_PROGRESS task to BLOCKED with a recorded event.
    The attempt counter is the caller's responsibility: capability
    mismatches do not consume an attempt, timeouts/errors do."""
    payload = {"blocker_type": blocker_type, "reason": reason}
    if extra:
        payload.update(extra)
    return svc.record_event(store, tenant_id, task, "TASK_BLOCKED",
                            "AGENT", agent_code, payload)


def execute_task(store, tenant_id, task, agent_code, provider=None,
                 context=None):
    """Execute one claimed task through its provider adapter.

    Returns an AdapterResult. A blocked outcome (mismatch/timeout)
    is returned with status "blocked" and the task already BLOCKED;
    an unknown provider or a lease/ownership violation raises
    ApiError instead, with no state change.
    """
    if task["status"] != "IN_PROGRESS":
        raise ApiError(400, "INVALID_STATE_TRANSITION",
                       "Only a running task can be executed.",
                       {"current_status": task["status"]})
    owner = store.agents.get(task.get("owner_agent_id") or "")
    if owner is None or owner["agent_code"] != agent_code:
        raise ApiError(403, "FORBIDDEN",
                       "Only the task owner may execute this task.",
                       {"assigned_to": owner["agent_code"] if owner else None,
                        "executed_by": agent_code})
    lease = _parse_dt(task.get("lease_until"))
    if lease is None or lease <= datetime.now(timezone.utc):
        raise ApiError(409, "LEASE_EXPIRED",
                       "The execution lease has expired; heartbeat or "
                       "re-claim the task before executing.",
                       {"task_id": task["id"]})

    agent_provider = (owner.get("provider") or "muse").strip().lower()
    requested = (provider or agent_provider).strip().lower()
    if requested != agent_provider:
        if task.get("fallback_provider") != requested:
            raise ApiError(400, "VALIDATION_ERROR",
                           "A provider other than the owner's requires "
                           "fallback_provider set on the task by the "
                           "Orchestrator.",
                           {"provider": requested,
                            "agent_provider": agent_provider,
                            "fallback_provider": task.get("fallback_provider")})

    registry = default_registry()
    try:
        adapter = registry.get(requested)
    except UnknownProvider as exc:
        raise ApiError(400, "UNKNOWN_PROVIDER", str(exc), exc.details)

    required = adapter.required_capabilities(task)
    if not adapter.supports(task):
        try:
            raise CapabilityMismatch(requested, required,
                                     adapter.capabilities())
        except CapabilityMismatch as exc:
            _block_task(store, tenant_id, task, agent_code,
                        "capability_mismatch", str(exc),
                        {"provider": requested,
                         "required_capabilities": required,
                         "missing_capabilities": exc.missing,
                         "attempt_count": task["attempt_count"],
                         "max_attempts": task["max_attempts"]})
            return AdapterResult(
                status="blocked", output_ref=None,
                summary=(f"Task blocked: provider '{requested}' cannot "
                         f"satisfy required capabilities {exc.missing}."),
                evidence=[], duration_ms=0,
                attempt=task["attempt_count"], provider=requested)

    ctx = dict(context or {})
    ctx.setdefault("agent_code", agent_code)
    ctx.setdefault("provider", requested)
    try:
        result = adapter.execute(task, ctx)
    except AdapterTimeout as exc:
        task["attempt_count"] += 1
        escalated = task["attempt_count"] >= task["max_attempts"]
        _block_task(store, tenant_id, task, agent_code, "adapter_timeout",
                    str(exc),
                    {"provider": requested,
                     "timeout_ms": ADAPTER_TIMEOUT_MS,
                     "attempt_count": task["attempt_count"],
                     "max_attempts": task["max_attempts"],
                     "escalated_to_human": escalated})
        return AdapterResult(
            status="blocked", output_ref=None,
            summary=(f"Task blocked: provider '{requested}' timed out "
                     f"after {ADAPTER_TIMEOUT_MS} ms."),
            evidence=[], duration_ms=ADAPTER_TIMEOUT_MS,
            attempt=task["attempt_count"], provider=requested)
    except AdapterError as exc:
        task["attempt_count"] += 1
        escalated = task["attempt_count"] >= task["max_attempts"]
        _block_task(store, tenant_id, task, agent_code, "adapter_error",
                    str(exc),
                    {"provider": requested,
                     "attempt_count": task["attempt_count"],
                     "max_attempts": task["max_attempts"],
                     "escalated_to_human": escalated})
        return AdapterResult(
            status="blocked", output_ref=None,
            summary=f"Task blocked: adapter error: {exc.message}",
            evidence=[], duration_ms=0,
            attempt=task["attempt_count"], provider=requested)

    if result.status == "failed":
        task["attempt_count"] += 1
        escalated = task["attempt_count"] >= task["max_attempts"]
        _block_task(store, tenant_id, task, agent_code, "adapter_failed",
                    result.summary or "Adapter reported failure.",
                    {"provider": requested,
                     "attempt_count": task["attempt_count"],
                     "max_attempts": task["max_attempts"],
                     "escalated_to_human": escalated})
        result.attempt = task["attempt_count"]
        return result

    # Success: evidence only. No state change; the owner still
    # submits and QA still gates. Re-executing the same provider
    # for the same task returns the stored result without duplicating
    # evidence (mock results are deterministic).
    stored = task.get("adapter_result") or {}
    if stored.get("provider") == requested and stored.get("output_ref") == result.output_ref:
        return AdapterResult(**stored)
    task["adapter_result"] = result.to_dict()
    task["result_ref"] = result.output_ref
    task["result_summary"] = result.summary
    merged = list(task.get("evidence") or [])
    for item in result.evidence:
        if item not in merged:
            merged.append(item)
    task["evidence"] = merged
    task["lease_until"] = svc._iso(svc._now_dt() + svc.LEASE)
    task["last_heartbeat_at"] = svc.utcnow()
    svc.log_event(store, tenant_id, task["id"], owner["id"], "AGENT",
                  "ADAPTER_EXECUTED", "IN_PROGRESS", "IN_PROGRESS",
                  {"provider": requested, "output_ref": result.output_ref,
                   "summary": result.summary,
                   "evidence": result.evidence,
                   "duration_ms": result.duration_ms,
                   "attempt": result.attempt})
    return result
