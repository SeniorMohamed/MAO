"""Phase 6 notifications: payload builders + secret rejection.

The Telegram bot sends plain-text notifications only. These tests
pin: one correct payload per event type, no buttons / approval
actions anywhere in a payload, and a hard refusal whenever a
payload (or its input data) looks like it contains a secret.
"""

import importlib.util
import pathlib

import pytest

_HERE = pathlib.Path(__file__).resolve().parents[2]
_NOTIF_PATH = _HERE / "apps" / "telegram-bot" / "notifications.py"


def _load_notifications():
    spec = importlib.util.spec_from_file_location(
        "ai_company_notifications", _NOTIF_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


notif = _load_notifications()

CHAT = -1000000000000
BASE = {"task_id": "tsk-123", "title": "Write the pilot report",
        "agent_code": "AGT-002"}


def test_all_event_types_build_plain_text_payloads():
    cases = {
        "task_assigned": {**BASE, "score": 0.87, "reason": "best skill match"},
        "task_blocked": {**BASE, "reason": "dependency missing", "attempts": 2},
        "qa_verdict": {**BASE, "verdict": "APPROVED", "notes": "clean"},
        "approval_requested": {**BASE, "action": "execute_task",
                               "target_resource": "task:tsk-123",
                               "governance_level": 3,
                               "requested_by": "ORCHESTRATOR",
                               "expires_at": "2026-12-03T00:00:00Z"},
        "approval_decided": {**BASE, "action": "execute_task",
                             "target_resource": "task:tsk-123",
                             "decision": "APPROVE", "decided_by": "mohamed"},
        "task_done": {**BASE, "result_summary": "report delivered"},
    }
    assert set(cases) == set(notif.EVENT_TYPES)
    for event_type, data in cases.items():
        payload = notif.build_notification(event_type, data, chat_id=CHAT)
        assert set(payload) == {"chat_id", "text"}
        assert payload["chat_id"] == CHAT
        assert "Write the pilot report" in payload["text"]
        # No buttons, no approval actions: plain text only.
        assert "inline_keyboard" not in payload["text"]
        assert "callback_data" not in payload["text"]
        assert "reply_markup" not in payload["text"]


def test_qa_verdict_and_approval_decision_text():
    approved = notif.build_notification(
        "qa_verdict", {**BASE, "verdict": "APPROVED"}, chat_id=CHAT)
    assert "QA verdict: APPROVED" in approved["text"]
    rework = notif.build_notification(
        "qa_verdict", {**BASE, "verdict": "REWORK", "notes": "fix tests"},
        chat_id=CHAT)
    assert "QA verdict: REWORK" in rework["text"]
    assert "fix tests" in rework["text"]
    decided = notif.build_notification(
        "approval_decided", {**BASE, "decision": "REJECT",
                             "decided_by": "mohamed", "action": "deploy",
                             "target_resource": "task:tsk-123"},
        chat_id=CHAT)
    assert "Approval decided: REJECT" in decided["text"]
    assert "mohamed" in decided["text"]
    requested = notif.build_notification(
        "approval_requested",
        {**BASE, "action": "execute_task", "target_resource": "task:tsk-123",
         "governance_level": 3, "requested_by": "ORCHESTRATOR",
         "expires_at": "2026-12-03T00:00:00Z"}, chat_id=CHAT)
    # The request tells Mohamed the API is the only decision route.
    assert "POST /api/v1/approvals/{id}/decision" in requested["text"]


def test_unknown_event_missing_chat_and_bad_verdict_rejected():
    with pytest.raises(ValueError, match="Unknown notification event"):
        notif.build_notification("task_deleted", BASE, chat_id=CHAT)
    with pytest.raises(ValueError, match="chat_id"):
        notif.build_notification("task_done", BASE)
    with pytest.raises(ValueError, match="qa_verdict"):
        notif.build_notification("qa_verdict", {**BASE, "verdict": "MAYBE"},
                                 chat_id=CHAT)
    with pytest.raises(ValueError, match="decision"):
        notif.build_notification("approval_decided",
                                 {**BASE, "decision": "LATER"},
                                 chat_id=CHAT)


def test_payload_builder_rejects_secrets():
    # A Telegram bot token smuggled into any field is refused.
    token = "123456789:" + "A" * 35
    with pytest.raises(ValueError, match="secret"):
        notif.build_notification("task_done",
                                 {**BASE, "result_summary": f"token {token}"},
                                 chat_id=CHAT)
    # A labelled API key is refused, in data and in rendered text.
    with pytest.raises(ValueError, match="secret"):
        notif.build_notification("task_blocked",
                                 {**BASE, "reason": "api_key=sk-live-12345678"},
                                 chat_id=CHAT)
    with pytest.raises(ValueError, match="secret"):
        notif.build_notification("task_done",
                                 {**BASE, "result_summary": "sk-abcdefgh12345678"},
                                 chat_id=CHAT)
    with pytest.raises(ValueError, match="secret"):
        notif.build_notification("task_done",
                                 {**BASE, "result_summary": "password=hunter2"},
                                 chat_id=CHAT)
    # Clean payloads still build after the rejections.
    ok = notif.build_notification("task_done",
                                  {**BASE, "result_summary": "all good"},
                                  chat_id=CHAT)
    assert ok["text"].endswith("all good")
