# Phase 3 — Muse Adapter (mock only)

Implemented in Phase 3 as a deterministic mock:
`core/adapters/muse_mock.py` (`MuseMockAdapter`, provider `muse`).
Same task → same result (hash-based, no randomness, no network).
No real Muse account is linked, no session, no token, no credential.

A real Muse adapter is a future phase, on a human decision, with
credentials held outside the repo.
