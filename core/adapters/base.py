"""ProviderAdapter contract — Phase 3 (SPEC-1.0).

Every provider adapter implements this interface, mock or real, so
the Execution Manager can route work without knowing which provider
is behind the name. Agent identity is independent of provider: a
provider name is recorded, no provider session/token/credential
exists in the repo.
"""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from core.adapters.errors import FORBIDDEN_OPERATIONS, AdapterError

# Execution budget for one adapter run. Mock adapters finish in
# milliseconds; the budget exists so a future real adapter has a
# hard bound, and so a timeout is a recorded BLOCKED event rather
# than a hung lease. Actual value used: 30,000 ms.
ADAPTER_TIMEOUT_MS = 30_000


@dataclass
class AdapterResult:
    """The outcome of one adapter run. Evidence, not a state change.

    `status`: "ok" (work produced), "failed" (adapter error, no
    usable output), "blocked" (could not run: capability mismatch
    or timeout — the task is BLOCKED with a recorded event).
    """

    status: str  # ok | failed | blocked
    output_ref: str | None = None
    summary: str = ""
    evidence: list[str] = field(default_factory=list)
    duration_ms: int = 0
    attempt: int = 0
    provider: str = ""

    def __post_init__(self):
        if self.status not in ("ok", "failed", "blocked"):
            raise ValueError(
                f"AdapterResult.status must be ok|failed|blocked, "
                f"got {self.status!r}.")

    def to_dict(self) -> dict:
        return {"status": self.status, "output_ref": self.output_ref,
                "summary": self.summary, "evidence": list(self.evidence),
                "duration_ms": self.duration_ms, "attempt": self.attempt,
                "provider": self.provider}


def deterministic_digest(provider: str, task_id: str, title: str) -> str:
    """Stable hash keying a mock result to its task. No randomness,
    no clock, no network: the same task always yields the same
    digest, hence the same mock result."""
    raw = f"{provider}:{task_id}:{title or ''}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def build_mock_result(provider: str, task: dict,
                      context: dict | None = None) -> AdapterResult:
    """Deterministic mock result keyed by task id (hash-based, no
    randomness, no network, no clock). The same task always yields
    the same result: same output_ref, summary, evidence and
    duration_ms. `context={"simulate_timeout": True}` raises
    AdapterTimeout — the deterministic test hook for the timeout
    path; it never sleeps and never waits out the budget."""
    from core.adapters.errors import AdapterTimeout

    ctx = context or {}
    if ctx.get("simulate_timeout"):
        raise AdapterTimeout(provider, ADAPTER_TIMEOUT_MS)
    task_id = task.get("id", "")
    title = task.get("title", "")
    digest = deterministic_digest(provider, task_id, title)
    # Hash-derived, 5-49 ms: deterministic, never measured wall time.
    duration_ms = 5 + int(digest[:6], 16) % 45
    return AdapterResult(
        status="ok",
        output_ref=f"mock://{provider}/tasks/{task_id}#{digest[:12]}",
        summary=(f"Mock {provider} execution for task '{title}': "
                 f"deterministic draft output recorded as evidence; "
                 f"no real provider call was made."),
        evidence=[f"mock:{provider}:plan:{digest[:8]}",
                  f"mock:{provider}:draft:{digest[8:16]}",
                  f"mock:{provider}:checks:{digest[16:24]}"],
        duration_ms=duration_ms,
        attempt=int(task.get("attempt_count", 0) or 0),
        provider=provider)


class ProviderAdapter(ABC):
    """One provider behind one name. Never assigns, never approves,
    never changes task state, never calls publish/delete/pay/activate.
    """

    # Provider name as recorded on the agent (`provider` field).
    name: str = ""

    # Capabilities this provider can execute, from the closed
    # SPEC-1.0 / 00101.docx §2 vocabulary.
    _capabilities: tuple[str, ...] = ()

    def capabilities(self) -> list[str]:
        return sorted(self._capabilities)

    def required_capabilities(self, task: dict) -> list[str]:
        """Union of the task's required capabilities, from both places
        they can be declared: the top-level `required_capabilities`
        field and `input_data.required_capabilities`."""
        required = list(task.get("required_capabilities") or [])
        extra = (task.get("input_data") or {}).get("required_capabilities") or []
        seen = set()
        merged = []
        for cap in required + list(extra):
            if cap not in seen:
                seen.add(cap)
                merged.append(cap)
        return merged

    def supports(self, task: dict) -> bool:
        """True when this provider can do everything the task
        requires. A False here is a capability mismatch: the task
        goes BLOCKED with a recorded event, never a silent skip."""
        available = set(self._capabilities)
        return all(c in available for c in self.required_capabilities(task))

    @abstractmethod
    def execute(self, task: dict, context: dict | None = None) -> AdapterResult:
        """Run the task's work. Must be deterministic for mocks and
        must not change task state, assign, approve, or touch a
        forbidden operation. Raises AdapterTimeout / AdapterError
        on failure; the Execution Manager records the event."""
        raise NotImplementedError

    def health(self) -> bool:
        """True when the adapter can serve work. Mock adapters are
        always healthy; a real adapter checks its connection here."""
        return True

    def assert_allowed(self, operation: str) -> None:
        """Guard for the forbidden set. Any adapter code about to
        perform a sensitive operation calls this first; it raises
        rather than letting publish/delete/pay/activate happen."""
        if (operation or "").strip().lower() in FORBIDDEN_OPERATIONS:
            raise AdapterError(
                f"Operation '{operation}' is forbidden for provider "
                f"adapters; it needs recorded human approval (Phase 5).",
                {"operation": operation, "provider": self.name})
