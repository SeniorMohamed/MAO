# Phase 5 — Authorization (IMPLEMENTED 2026-12-02)

Permission enforcement. Implemented in Phase 5 as the Policy
Engine (`core/policy-engine/engine.py`): the SPEC-1.0 S3
per-agent allowed/forbidden matrix, deny-by-default, sensitive
operations denied for every agent, governance-level approval
gates (level 2/3 execution needs a recorded Mohamed approval;
level 3 also needs a QA verdict on that approval). Enforced at
every mutating API endpoint and on every ACCP send — a request
that skips the check is a bug, and the tests assert the check runs.
