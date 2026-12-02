"""Muse mock adapter — Phase 3 (mock only).

Provider name 'muse' only. Deterministic mock results keyed by task
id (hash-based, no randomness, no network, no clock). No real Muse
account is linked, no session, no token, no credential exists.

Muse is the provider of all six registry agents (Phase 1), so this
adapter's capabilities cover the full executor vocabulary: every
capability an executing agent (AGT-002..AGT-005) can hold.
"""

from core.adapters.base import (AdapterResult, ProviderAdapter,
                                build_mock_result)


class MuseMockAdapter(ProviderAdapter):
    name = "muse"

    _capabilities = (
        # Engineering (AGT-002)
        "code_generation", "code_review", "debugging", "testing",
        # Automation (AGT-003)
        "workflow_building", "integration", "notification_templates",
        "workflow_testing",
        # Data Engineering (AGT-004)
        "schema_design", "migrations", "data_integrity", "read_queries",
        "integrity_reporting",
        # Infrastructure (AGT-005)
        "deployment_preparation", "health_monitoring", "backup",
        "certificates_domains", "deployment_planning",
        # Management (AGT-001, proposal vocabulary)
        "planning", "task_proposal", "summarising",
        "approval_request_drafting", "board_monitoring",
    )

    def execute(self, task: dict, context: dict | None = None) -> AdapterResult:
        return build_mock_result(self.name, task, context)
