"""Adapter errors — Phase 3 (SPEC-1.0 error envelope).

Every error carries the HTTP status and SPEC code it maps to, so the
API layer can raise it as an ApiError without inventing a mapping.
"""

# Operations no adapter may ever perform. Publish/delete/pay/activate
# are Phase 5 sensitive operations, gated by recorded human approval.
FORBIDDEN_OPERATIONS = ("publish", "delete", "pay", "activate")


class AdapterError(Exception):
    """Base adapter failure. A failure is an event, never silent."""

    status = 400
    code = "ADAPTER_ERROR"

    def __init__(self, message: str, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class UnknownProvider(AdapterError):
    """No adapter is registered for the requested provider name.

    SPEC error envelope, 400. The caller must name a registered
    provider; there is no silent substitution with another one.
    """

    status = 400
    code = "UNKNOWN_PROVIDER"

    def __init__(self, provider: str, known: list[str] | None = None):
        super().__init__(
            f"No adapter is registered for provider '{provider}'.",
            {"provider": provider, "known_providers": sorted(known or [])})
        self.provider = provider


class CapabilityMismatch(AdapterError):
    """The adapter cannot do what the task requires.

    Raised when `supports()` is False. The Execution Manager turns
    this into a BLOCKED task with a recorded event — never a silent
    skip, never a fallback to another provider.
    """

    status = 400
    code = "CAPABILITY_MISMATCH"

    def __init__(self, provider: str, required: list[str],
                 available: list[str]):
        missing = [c for c in required if c not in set(available)]
        super().__init__(
            f"Provider '{provider}' cannot satisfy required capabilities "
            f"{missing}.",
            {"provider": provider, "required_capabilities": list(required),
             "missing_capabilities": missing,
             "adapter_capabilities": sorted(available)})
        self.provider = provider
        self.missing = missing


class AdapterTimeout(AdapterError):
    """The adapter did not finish inside its execution budget.

    The Execution Manager turns this into a BLOCKED task, raises the
    attempt counter, and — at max_attempts — records an escalation
    note for human review.
    """

    status = 504
    code = "ADAPTER_TIMEOUT"

    def __init__(self, provider: str, timeout_ms: int):
        super().__init__(
            f"Provider '{provider}' timed out after {timeout_ms} ms.",
            {"provider": provider, "timeout_ms": timeout_ms})
        self.provider = provider
        self.timeout_ms = timeout_ms
