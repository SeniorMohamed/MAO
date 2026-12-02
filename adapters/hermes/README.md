# Phase 3 — Hermes Adapter (mock only)

Implemented in Phase 3 as a deterministic mock:
`core/adapters/hermes_mock.py` (`HermesMockAdapter`, provider
`hermes`). Same contract as the Muse mock, narrower capabilities
(code + workflow work; no schema design, migrations, deployment
or infrastructure).

Hermes is a provider only: it executes assigned work, NEVER
approves, never assigns, never changes governance. Approver is
Mohamed ONLY. No real Hermes account is linked, no credential exists.
