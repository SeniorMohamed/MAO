"""Adapter registry — Phase 3 (SPEC-1.0).

Providers are registered by name; `get(name)` raises
UnknownProvider (SPEC error envelope, 400) for anything unknown.
There is no default provider and no silent fallback substitution:
if a task needs another provider, the Orchestrator records it
explicitly as `fallback_provider` on the task, and only then may
the Execution Manager use it.
"""

from core.adapters.base import ProviderAdapter
from core.adapters.errors import UnknownProvider
from core.adapters.hermes_mock import HermesMockAdapter
from core.adapters.muse_mock import MuseMockAdapter


class AdapterRegistry:
    """Name -> adapter. Registration is explicit; lookup is strict."""

    def __init__(self):
        self._adapters: dict[str, ProviderAdapter] = {}

    def register(self, adapter: ProviderAdapter) -> None:
        if not adapter.name:
            raise ValueError("Cannot register an adapter with no name.")
        self._adapters[adapter.name] = adapter

    def get(self, name: str) -> ProviderAdapter:
        adapter = self._adapters.get((name or "").strip().lower())
        if adapter is None:
            raise UnknownProvider(name, known=self.providers())
        return adapter

    def providers(self) -> list[str]:
        return sorted(self._adapters)

    def list_capabilities(self) -> dict[str, list[str]]:
        """Provider name -> sorted capabilities it can execute."""
        return {name: self._adapters[name].capabilities()
                for name in self.providers()}

    def health(self) -> dict[str, bool]:
        return {name: self._adapters[name].health()
                for name in self.providers()}


def default_registry() -> AdapterRegistry:
    """The Phase 3 registry: mock adapters only. No real provider
    is registered; adding one needs a human decision and real
    credentials held outside the repo (Phase 3+)."""
    registry = AdapterRegistry()
    registry.register(MuseMockAdapter())
    registry.register(HermesMockAdapter())
    return registry
