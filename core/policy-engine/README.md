# Phase 5 — Policy Engine (IMPLEMENTED 2026-12-02)

Governance levels (SPEC-1.0 S3) enforcement. Implemented in Phase 5:
`engine.py` (PolicyEngine.check / enforce), `approvals.py` (approval
lifecycle). Permissions in the registry are no longer data only —
the engine enforces them at every mutating endpoint.

- `PolicyEngine.check(agent, action, task) -> Decision` (allow/deny,
  reason, level). Deny-by-default. Checks in order: actor exists
  and is not UNAVAILABLE → action known and in the actor's allow
  set, not in registry `forbidden`, not contradicting the boolean
  flags → sensitive-operation list → governance level of the task
  → approval present and valid.
- Sensitive operations (always level 3, always Mohamed, no agent
  ever performs them): publish, delete, pay, activate, deploy,
  change secrets, change permissions.
- Approver is Mohamed ONLY. No second approver, no approver group,
  no delegation to Hermes or any agent. No policy change at runtime
  by an agent. No "admin override" path.
- Audit: `security/audit/audit.py` — every decision (allow AND
  deny) is one activity_log row (POLICY_ALLOW / POLICY_DENY).
