"""Telegram notification payloads — Phase 6, notifications ONLY.

One builder per event type (the six events from the Phase 6 design
note). The builder turns an event into a plain-text Telegram
`sendMessage` payload: `{"chat_id": ..., "text": ...}`.

Hard rules (SPEC-1.0 ADR-06, Phase 5 governance):
- Plain text only. NO inline keyboards, NO approval buttons, NO
  "tap to approve": approval happens only as a recorded API
  decision by Mohamed (POST /api/v1/approvals/{id}/decision).
  Telegram only notifies.
- NO secrets, ever. `build_notification` scans the rendered text
  (and every string in the input data) for secret-like content —
  a bot token, an API key, a password — and raises ValueError
  instead of building the payload. A token belongs in the
  environment (`TELEGRAM_BOT_TOKEN`, see .env.example), never in
  a message, a test, or this repo.
- One-way out: the bot sends notifications and answers read-only
  status queries (see bot.py). It never executes a task, never
  changes state, never approves anything.
"""

import re

EVENT_TYPES = (
    "task_assigned",
    "task_blocked",
    "qa_verdict",
    "approval_requested",
    "approval_decided",
    "task_done",
)

# Secret-shaped content that must never appear in a notification.
# - Telegram bot token: <digits>:<~35 chars> (Bot API format).
# - Generic API key: sk-... / sk_live_... style.
# - A labelled credential: a credential word (token, key, secret,
#   password, bearer) followed by a colon or an equals sign.
_SECRET_PATTERNS = (
    re.compile(r"\b\d{6,}:[A-Za-z0-9_-]{30,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"(?i)\b(bot[_-]?token|api[_-]?key|secret|password|bearer)\b\s*[:=]\s*\S+"),
)


def _scan_for_secrets(value, where: str) -> None:
    if isinstance(value, str):
        for pattern in _SECRET_PATTERNS:
            if pattern.search(value):
                raise ValueError(
                    f"Notification {where} looks like it contains a secret "
                    f"({pattern.pattern[:40]}...); refusing to build it.")
    elif isinstance(value, dict):
        for key, item in value.items():
            _scan_for_secrets(item, f"{where}.{key}")
    elif isinstance(value, (list, tuple)):
        for i, item in enumerate(value):
            _scan_for_secrets(item, f"{where}[{i}]")


def _line(label: str, value) -> str:
    if value is None or value == "":
        return ""
    return f"{label}: {value}\n"


def build_notification(event_type: str, data: dict,
                       chat_id: str | int | None = None) -> dict:
    """Build a Telegram sendMessage payload for one event.

    `data` carries only display fields (task id/title, agent code,
    verdict, action, ...). `chat_id` is the destination chat —
    the operations group "EVYNDRA | AI COMPANY OPERATIONS" in
    production; a test chat id in local tests. Raises ValueError
    for an unknown event type, a missing chat_id, or secret-like
    content anywhere in the payload.
    """
    if event_type not in EVENT_TYPES:
        raise ValueError(f"Unknown notification event type: {event_type!r}. "
                         f"Known: {', '.join(EVENT_TYPES)}.")
    if chat_id is None:
        chat_id = data.get("chat_id")
    if chat_id is None or str(chat_id) == "":
        raise ValueError("Notification needs a chat_id (destination chat).")
    _scan_for_secrets(data, "data")

    task = _line("Task", data.get("title"))
    task += _line("Task id", data.get("task_id"))
    agent = _line("Agent", data.get("agent_code"))

    if event_type == "task_assigned":
        text = ("Task assigned\n" + task + agent
                + _line("Score", data.get("score"))
                + _line("Reason", data.get("reason")))
    elif event_type == "task_blocked":
        text = ("Task blocked\n" + task + agent
                + _line("Reason", data.get("reason"))
                + _line("Attempts", data.get("attempts")))
    elif event_type == "qa_verdict":
        verdict = str(data.get("verdict") or "").upper()
        if verdict not in ("APPROVED", "REWORK"):
            raise ValueError("qa_verdict must be APPROVED or REWORK.")
        text = (f"QA verdict: {verdict}\n" + task + agent
                + _line("Notes", data.get("notes")))
    elif event_type == "approval_requested":
        text = ("Approval requested — Mohamed's decision needed\n"
                + _line("Action", data.get("action"))
                + _line("Resource", data.get("target_resource"))
                + task
                + _line("Governance level", data.get("governance_level"))
                + _line("Requested by", data.get("requested_by"))
                + _line("Expires", data.get("expires_at"))
                + "Decide via the API only: "
                  "POST /api/v1/approvals/{id}/decision.")
    elif event_type == "approval_decided":
        decision = str(data.get("decision") or "").upper()
        if decision not in ("APPROVE", "REJECT"):
            raise ValueError("decision must be APPROVE or REJECT.")
        text = (f"Approval decided: {decision}\n"
                + _line("Action", data.get("action"))
                + _line("Resource", data.get("target_resource"))
                + task
                + _line("Decided by", data.get("decided_by"))
                + _line("Note", data.get("note")))
    elif event_type == "task_done":
        text = ("Task DONE\n" + task + agent
                + _line("Result", data.get("result_summary")))

    text = text.rstrip("\n")
    _scan_for_secrets(text, "text")
    return {"chat_id": chat_id, "text": text}
