# Phase 6 — n8n Automation (notification workflows, DISABLED)

Implemented in Phase 6 as exported JSON only. **Every workflow
here is exported DISABLED (`"active": false`) and stays that way
in Phase 6.**

## Workflows (one per event type)

| File | Webhook path | Sends |
|---|---|---|
| `notify-task-assigned.json` | `ai-company/task-assigned` | Task assigned |
| `notify-task-blocked.json` | `ai-company/task-blocked` | Task blocked |
| `notify-qa-verdict.json` | `ai-company/qa-verdict` | QA verdict |
| `notify-approval-requested.json` | `ai-company/approval-requested` | Approval requested |
| `notify-approval-decided.json` | `ai-company/approval-decided` | Approval decided |
| `notify-task-done.json` | `ai-company/task-done` | Task DONE |

Each workflow is exactly two nodes: **Webhook in → Telegram
message**. The webhook receives the payload
`{chat_id, text}` built by `apps/telegram-bot/notifications.py`;
the Telegram node sends it as plain text. No buttons, no
approval actions, no decision-making.

## Hard rules

- **NEVER activated in Phase 6, and never activated by code.**
  Activation is a human decision by Mohamed, in the n8n UI, after
  morning review of Phase 6. No script, test, or workflow in this
  repo activates anything.
- **Notification worker only (SPEC-1.0 ADR-08).** No workflow
  writes state: there is no database node, no HTTP node calling
  a mutating API endpoint, and no node that decides an assignment,
  a state, or an approval.
- **Credentials are placeholders.** The Telegram credential in
  each export has `id: null` and must be configured in the n8n UI
  at import time. No token is in this repo.
- **Destination:** the operations group
  "EVYNDRA | AI COMPANY OPERATIONS".

## Tests

`tests/unit/test_n8n_workflows.py` checks every `*.json` here:
parses as JSON, `active` is `false`, node types are only Webhook
+ Telegram, and no database-write or API-mutation node exists.
