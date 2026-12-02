"""Provider adapters — Phase 3 (SPEC-1.0, mock only).

`core/adapters/` is the code home for provider adapters. The
per-provider notes/config templates stay in the top-level
`adapters/<name>/` directories; they hold no code.

Rules (frozen, Phase 3 design note):
- An adapter executes work only for a task already ASSIGNED and
  claimed by its owner agent, inside the lease. It never assigns,
  never changes state, never approves. Adapter output is evidence,
  not a state change: the Task Engine still moves IN_PROGRESS ->
  IN_QA_REVIEW on submit, and QA still gates.
- No real API calls, no live credentials, no real Muse/Hermes/
  OpenAI/Anthropic account linked. The two adapters shipped here
  are deterministic mocks: same task -> same result, no network,
  no randomness.
- No adapter may call publish/delete/pay/activate — those are
  Phase 5 sensitive operations, gated by recorded human approval.
- Approver is Mohamed ONLY. Hermes is a provider like any other:
  it executes assigned work, never approves, never assigns, never
  changes governance.
- No silent fallback substitution: fallback is explicit in the task
  record (`fallback_provider`, set by the Orchestrator only).
"""

from .base import AdapterResult, ProviderAdapter
from .errors import (AdapterError, AdapterTimeout, CapabilityMismatch,
                     UnknownProvider)
from .muse_mock import MuseMockAdapter
from .hermes_mock import HermesMockAdapter
from .registry import AdapterRegistry, default_registry

__all__ = ["AdapterError", "AdapterResult", "AdapterTimeout",
           "AdapterRegistry", "CapabilityMismatch", "HermesMockAdapter",
           "MuseMockAdapter", "ProviderAdapter", "UnknownProvider",
           "default_registry"]
