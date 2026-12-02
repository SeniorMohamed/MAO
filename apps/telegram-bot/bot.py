"""Telegram operations bot — skeleton, Phase 6.

Two jobs only, both read-only or send-only:
1. Send notifications built by notifications.build_notification
   (task assigned / blocked / QA verdict / approval requested /
   approval decided / task DONE) to the operations group.
2. Answer read-only status queries (/status, /tasks, /approvals)
   by calling GET /api/v1/... — never a write.

NOT in this skeleton (deliberately):
- No polling loop and no webhook handler yet: wiring the bot to
  Telegram updates is a Phase 7 (production) decision, after
  Mohamed reviews Phase 6. `status_text` / `tasks_text` /
  `approvals_text` are the pure reply builders the handler will
  call; `send_message` is the only outbound Telegram call.
- No command that executes a task, changes state, or approves
  anything. There is no /approve command and never will be:
  approval is a recorded API decision by Mohamed (Phase 5).
- No token in code, in tests, or in the repo. The bot token comes
  from the environment (TELEGRAM_BOT_TOKEN) and is passed to
  Telegram only inside the Authorization-free Bot API URL — it is
  never logged, never put in a message, and never stored.
"""

import importlib.util
import os
import pathlib
from urllib import request as urlrequest

try:
    # Normal package import (apps.telegram_bot is not a package name
    # — the directory has a hyphen — so this is for future
    # repackaging; the fallback below is the live path).
    from .notifications import EVENT_TYPES, build_notification
except ImportError:  # loaded directly by file path (tests, scripts)
    _here = pathlib.Path(__file__).resolve().parent
    _spec = importlib.util.spec_from_file_location(
        "ai_company_telegram_notifications", _here / "notifications.py")
    _mod = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)
    EVENT_TYPES = _mod.EVENT_TYPES
    build_notification = _mod.build_notification

OPERATIONS_GROUP = "EVYNDRA | AI COMPANY OPERATIONS"

# Read-only status commands. Each maps to GET endpoints only.
STATUS_COMMANDS = ("/status", "/tasks", "/approvals", "/help")


def send_message(bot_token: str, chat_id: str | int, text: str) -> dict:
    """POST one plain-text message via the Telegram Bot API.

    The token is used only here, in the request URL, and is never
    logged or returned. Raises RuntimeError without a token.
    Returns the parsed Telegram response (ok/result)."""
    if not bot_token:
        raise RuntimeError(
            "TELEGRAM_BOT_TOKEN is not set. Set it in the environment "
            "(see .env.example); never put a real token in the repo.")
    import json as _json

    body = _json.dumps({"chat_id": chat_id, "text": text}).encode()
    req = urlrequest.Request(
        f"https://api.telegram.org/bot{bot_token}/sendMessage",
        data=body, headers={"Content-Type": "application/json"},
        method="POST")
    with urlrequest.urlopen(req, timeout=30) as resp:
        return _json.loads(resp.read().decode())


def notify_event(event_type: str, data: dict,
                 bot_token: str | None = None,
                 chat_id: str | int | None = None) -> dict:
    """Build a notification payload and send it. Token/chat default
    to TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID from the environment."""
    token = bot_token or os.environ.get("TELEGRAM_BOT_TOKEN")
    target = chat_id or os.environ.get("TELEGRAM_CHAT_ID")
    payload = build_notification(event_type, data, chat_id=target)
    return send_message(token, payload["chat_id"], payload["text"])


def _api_get(api_base: str, org_id: str, path: str) -> dict:
    """GET one API endpoint. httpx is imported lazily so importing
    this module never needs the network."""
    import httpx

    resp = httpx.get(f"{api_base.rstrip('/')}{path}",
                     headers={"X-Organization-Id": org_id}, timeout=30)
    resp.raise_for_status()
    return resp.json()


def status_text(api_base: str, org_id: str) -> str:
    """Reply to /status: agent health + operations summary."""
    health = _api_get(api_base, org_id, "/api/v1/health/agents")
    report = _api_get(api_base, org_id, "/api/v1/reports/operations")
    lines = [
        "AI Company — status",
        f"Agents: {health['agents_total']} total, "
        f"{health['stale_agents']} with stale heartbeat, "
        f"{health['stale_lease_count']} stale lease(s).",
        f"Tasks: {report['tasks_total']} total, "
        f"{report['pending_approvals']} approval(s) pending.",
    ]
    for code, counts in sorted(report["per_agent"].items()):
        lines.append(f"  {code}: {counts['running']} running, "
                     f"{counts['assigned']} assigned, {counts['done']} done.")
    if report["blocked"]:
        lines.append("Blocked: " + ", ".join(
            t["title"] for t in report["blocked"]))
    return "\n".join(lines)


def tasks_text(api_base: str, org_id: str) -> str:
    """Reply to /tasks: task counts by state (the 10 states)."""
    report = _api_get(api_base, org_id, "/api/v1/reports/operations")
    lines = ["AI Company — tasks by state"]
    for state, count in report["by_status"].items():
        lines.append(f"  {state}: {count}")
    return "\n".join(lines)


def approvals_text(api_base: str, org_id: str) -> str:
    """Reply to /approvals: pending approvals awaiting Mohamed."""
    data = _api_get(api_base, org_id, "/api/v1/approvals?status=PENDING")
    items = data.get("items", [])
    if not items:
        return "No approvals pending."
    lines = ["Approvals pending — Mohamed's decision needed:"]
    for item in items:
        lines.append(f"  {item['action']} on {item['target_resource']} "
                     f"(level {item['governance_level']}, "
                     f"expires {item['expires_at']})")
    lines.append("Decide via the API only: "
                 "POST /api/v1/approvals/{id}/decision.")
    return "\n".join(lines)


def help_text() -> str:
    return ("AI Company operations bot — read-only.\n"
            "/status — agent health + operations summary\n"
            "/tasks — task counts by state\n"
            "/approvals — approvals pending Mohamed's decision\n"
            "This bot never approves, executes or changes state. "
            "Approval is a recorded API decision by Mohamed.")


def handle_command(command: str, api_base: str, org_id: str) -> str:
    """Route one status command to its reply builder. Unknown
    commands get /help. No command here writes anything."""
    if command == "/status":
        return status_text(api_base, org_id)
    if command == "/tasks":
        return tasks_text(api_base, org_id)
    if command == "/approvals":
        return approvals_text(api_base, org_id)
    return help_text()


__all__ = ["EVENT_TYPES", "OPERATIONS_GROUP", "STATUS_COMMANDS",
           "build_notification", "send_message", "notify_event",
           "status_text", "tasks_text", "approvals_text", "help_text",
           "handle_command"]
