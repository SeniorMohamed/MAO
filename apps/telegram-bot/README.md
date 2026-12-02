# Phase 6 — Telegram Operations Bot (skeleton)

Implemented in Phase 6 as a skeleton: notification payloads +
read-only status queries. **No polling loop, no webhook, no live
bot yet** — wiring the bot to Telegram updates is a Phase 7
(production) decision, after Mohamed reviews Phase 6.

## Files

- `notifications.py` — `build_notification(event_type, data,
  chat_id)`: one plain-text `sendMessage` payload per event.
  Events: `task_assigned`, `task_blocked`, `qa_verdict`,
  `approval_requested`, `approval_decided`, `task_done`.
- `bot.py` — `send_message` (the only outbound Telegram call),
  `notify_event`, and the read-only status replies
  (`/status`, `/tasks`, `/approvals`, `/help`) built from
  `GET /api/v1/...` only.
- `.env.example` — placeholders only. The real token lives in the
  environment (`TELEGRAM_BOT_TOKEN`), never in the repo.

## Hard rules

- **Notifications only.** No inline keyboards, no approval
  buttons, no "tap to approve". Approval is a recorded API
  decision by Mohamed (Phase 5:
  `POST /api/v1/approvals/{id}/decision`); Telegram only notifies.
- **No secret ever reaches a message.** `build_notification`
  scans the rendered text and the input data for secret-shaped
  content (bot token, API key, password) and raises `ValueError`
  instead of building the payload.
- **Nothing here executes or changes state.** No command runs a
  task, assigns, claims, completes, reviews, or approves. The
  status commands call `GET` endpoints only.
- **Destination:** the operations group
  "EVYNDRA | AI COMPANY OPERATIONS" (chat id in
  `TELEGRAM_CHAT_ID`; the name is a label, the id is what Telegram
  needs).
- Approver is Mohamed ONLY. Hermes acts only through Mohamed,
  never as an approver — including through this bot.
