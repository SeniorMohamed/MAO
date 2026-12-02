"""Hermes mock adapter — Phase 3 (mock only).

Provider name 'hermes' only. Same contract as the Muse mock:
deterministic mock results keyed by task id, no randomness, no
network, no real account, no credential.

Hermes is a provider like any other: it executes work it is
assigned, and nothing else. It is NEVER an approver, never assigns,
never changes governance — approvals are Mohamed ONLY, decided
2026-12-02. Its capability set is deliberately narrower than
Muse's: it covers code and workflow work, not schema design,
migrations, deployment preparation or infrastructure, so a task
requiring those capabilities against this provider is a capability
mismatch (task BLOCKED with a recorded event).
"""

from core.adapters.base import (AdapterResult, ProviderAdapter,
                                build_mock_result)


class HermesMockAdapter(ProviderAdapter):
    name = "hermes"

    _capabilities = (
        "code_generation", "code_review", "debugging", "testing",
        "workflow_building", "integration", "workflow_testing",
        "planning", "summarising",
    )

    def execute(self, task: dict, context: dict | None = None) -> AdapterResult:
        return build_mock_result(self.name, task, context)
