# Phase 3 — Provider Adapters — Design Note

Status: DESIGN ONLY. Written while Phase 2 is being built in the same repo.
Do not implement until Phase 2 commit "Phase 2: Task Management" is on
origin main and full pytest passes. No code in this note is live.

## Source of truth
- SPEC-1.0 (frozen): agent identity is independent of provider; a
  provider name is recorded, no provider session/token/credential
  exists in the repo.
- `core/agent-manager/registry.py`: AGT-001..AGT-006, all `provider='muse'`.
- Placeholders already in repo: `adapters/muse/README.md`,
  `adapters/hermes/README.md`, `adapters/openai/README.md`,
  `adapters/anthropic/README.md`, `adapters/local/README.md`.
- Phase 2 dependency: Task Engine + state machine + assignment.
  Adapters execute work only for tasks already ASSIGNED and claimed
  by their owner agent; they never assign, never change state, never
  approve.

## What Phase 3 builds (in order)
1. `core/adapters/` (new package, alongside `adapters/` placeholders —
   keep one home: `core/adapters/` is the code, `adapters/<name>/`
   keeps per-provider notes/config templates):
   - `base.py` — `ProviderAdapter` ABC: `name`, `capabilities()`,
     `supports(task) -> bool`, `execute(task, context) -> AdapterResult`,
     `health() -> bool`. `AdapterResult` = deterministic dataclass
     (`status: ok|failed|blocked`, `output_ref`, `summary`,
     `evidence: list[str]`, `duration_ms`, `attempt`).
   - `registry.py` — `AdapterRegistry`: register by provider name,
     `get(name)` raises `UnknownProvider` (SPEC error envelope, 400),
     `list_capabilities()`. No provider is a default fallback that
     silently substitutes another — fallback is explicit in the task
     record (`fallback_provider`, set by Orchestrator only).
   - `errors.py` — `AdapterError`, `UnknownProvider`,
     `CapabilityMismatch`, `AdapterTimeout`.
2. `muse_mock.py` — Muse mock adapter. Returns deterministic mock
   results keyed by task id (hash-based, no randomness, no network).
   Records provider name `muse` only.
3. `hermes_mock.py` — Hermes mock adapter, same contract. Hermes is
   a provider like any other: it executes work it is assigned, it is
   NEVER an approver, never assigns, never changes governance.
   (Approver = Mohamed only, decided 2026-12-02 20:40 EET.)
4. Capability negotiation: `supports()` checks the agent's registry
   capabilities against `task.input_data.required_capabilities`;
   mismatch → task BLOCKED with a recorded event, not a silent skip.
5. Wiring: Execution Manager (`core/execution-manager/`) calls the
   adapter for the task's owner agent only, inside the lease.
   Adapter output is evidence, not a state change: the engine still
   moves IN_PROGRESS → IN_QA_REVIEW on submit, and QA still gates.

## Deliberately NOT in Phase 3
- No real API calls, no live credentials, no real Muse/Hermes/
  OpenAI/Anthropic account linked, no keys in repo or env.
  `.env.example` stays placeholders only.
- No provider adapter for a provider not in the registry.
- No adapter may call publish/delete/pay/activate — those are
  Phase 5 sensitive operations, gated by recorded human approval.
- No change to the 10-state machine, RLS, or the approval model.

## Tests (must pass before push)
- `tests/unit/test_adapters.py`: contract for every adapter
  (same interface, same result shape); mock Muse/Hermes deterministic
  (same task → same result twice); unknown provider rejected;
  capability mismatch → BLOCKED event; adapter timeout → attempt
  counter rises, task BLOCKED (failure = event, never silent).
- `tests/integration/test_adapter_flow.py`: ASSIGNED → claim →
  adapter execute (mock) → submit → IN_QA_REVIEW, end to end.

## Gate to Phase 4
Full pytest green, commit "Phase 3: Provider Adapters (mock only)",
pushed to origin main, SHA verified via `git ls-remote origin HEAD`.
