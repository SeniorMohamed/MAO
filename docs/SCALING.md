# Scaling Notes — AI Company (Phase 7)

The system is a **modular monolith** by design (SPEC-1.0): one
API process, with the split points already in the skeleton. Phase 7
adds no new service; it records where the monolith splits when —
and if — load ever demands it. Nothing here is built in Phase 7.

## Split points already in the skeleton

| Piece | Where it lives | Split when |
|---|---|---|
| API | `apps/api/` (FastAPI, `/api/v1`) | First: run more replicas behind a load balancer. Stateless except the in-memory store — replicas need the shared store first (Supabase wiring). |
| Task Engine | `core/task-engine/` (state machine, assignment, lease, sweep) | When task volume grows: extract to its own worker pool. The sweep (`POST /api/v1/tasks/sweep-stale`) is already a discrete job; it becomes a scheduled worker. |
| Adapters | `core/adapters/` + `core/execution-manager/` | When provider calls get slow or numerous: adapter workers scale independently of the API. Provider identity is independent of agent identity (ADR-04), so a new provider never renames an agent. |
| ACCP | `protocols/accp/` (envelope, router, ACK, heartbeat, idempotency) | When message volume grows: the router becomes a queue consumer. The envelope is versioned (`ACCP/1.0`), so the wire format survives the split. |
| Policy Engine | `core/policy-engine/` (check/enforce, approvals, audit) | Last, if ever: policy is cheap (in-process checks + audit rows) and must stay consistent. Splitting it risks two different answers to the same question. |

## What scales first

1. **Task Engine workers** — the sweep, assignment scoring and
   lease expiry are the first CPU-bound work. They are pure
   functions over the store; they scale horizontally once the
   store is shared (Supabase).
2. **Adapters** — provider execution is the first I/O-bound work
   (today mock-only, 5–49 ms). Real provider calls will dominate
   latency; adapter workers scale independently.

## What does NOT scale by adding agents

**Approvals — one human.** Every sensitive operation and every
level-2/level-3 execution needs a recorded Mohamed approval
(single-use, 24h expiry). Adding agents creates more work
awaiting approval; it never creates more approval capacity.
If pending approvals pile up, the fix is a human decision about
governance (e.g. which level a task class needs), never more
agents and never an auto-approver. There is no auto-approve path
in code and none may be added by a scaling step.

Similarly, QA (AGT-006) is a single review gate: more producers
without more review capacity just grows the IN_QA_REVIEW queue.

## What to measure before splitting anything

- Error rate on `/api/v1` (5xx share) — see monitoring notes.
- Lease expiries per day and blocked-task age — a rising trend
  means the sweep or the agents are behind, not that the API
  needs replicas.
- Pending approvals and their age — the human bottleneck, visible
  in `GET /api/v1/reports/operations`.

No split is made on a hunch. A split needs a measured bottleneck
and Mohamed's go-ahead.
