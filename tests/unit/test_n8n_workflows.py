"""Phase 6 n8n exports: JSON validity + disabled + notify-only.

Every file under automation/n8n/ must parse as JSON, be exported
DISABLED (active: false), and contain only a notification Webhook
in and a Telegram message out — no database-write node, no HTTP
node calling a mutating API endpoint, no decision-making node.
"""

import json
import pathlib

N8N_DIR = pathlib.Path(__file__).resolve().parents[2] / "automation" / "n8n"

ALLOWED_NODE_TYPES = {"n8n-nodes-base.webhook", "n8n-nodes-base.telegram"}

# Node types / integrations that would write state or decide
# something. Any of these in an export fails the suite. (Generic
# words like "if" or "set" are NOT checked here — they appear in
# innocent fields such as "Notify" and "settings"; node types are
# pinned exactly by test_workflows_are_webhook_in_to_telegram_out_only.)
FORBIDDEN_SUBSTRINGS = (
    "postgres", "supabase", "mysql", "mongo", "httpRequest",
    "executeCommand", "n8n-nodes-base.code",
)


def _workflows():
    files = sorted(N8N_DIR.glob("*.json"))
    assert files, "no n8n workflow exports found"
    return files


def test_every_workflow_parses_and_is_disabled():
    for path in _workflows():
        workflow = json.loads(path.read_text())
        assert workflow["active"] is False, f"{path.name} is not disabled"
        assert workflow["name"].startswith("AI Company — Notify ")
        assert len(workflow["nodes"]) == 2
        assert workflow["connections"], f"{path.name} has no connections"


def test_workflows_are_webhook_in_to_telegram_out_only():
    for path in _workflows():
        workflow = json.loads(path.read_text())
        types = [n["type"] for n in workflow["nodes"]]
        assert types == ["n8n-nodes-base.webhook",
                         "n8n-nodes-base.telegram"], path.name
        assert set(types) <= ALLOWED_NODE_TYPES
        webhook, telegram = workflow["nodes"]
        assert webhook["parameters"]["httpMethod"] == "POST"
        assert webhook["parameters"]["path"].startswith("ai-company/")
        assert telegram["parameters"]["text"] == "={{ $json.text }}"
        assert telegram["parameters"]["chatId"] == "={{ $json.chat_id }}"
        # The Telegram node sends plain text: no buttons, no
        # approval actions in the export.
        assert "replyMarkup" not in json.dumps(telegram["parameters"])


def test_no_workflow_writes_state_or_decides():
    for path in _workflows():
        raw = path.read_text().lower()
        for needle in FORBIDDEN_SUBSTRINGS:
            assert needle not in raw, f"{path.name} contains {needle!r}"
        workflow = json.loads(path.read_text())
        for node in workflow["nodes"]:
            assert "credential" not in node.get("type", "").lower()
        # No credential id is real: the Telegram credential is a
        # placeholder (null id) to be configured in the n8n UI.
        telegram = workflow["nodes"][1]
        assert telegram["credentials"]["telegramApi"]["id"] is None


def test_one_workflow_per_notification_event():
    names = {p.stem for p in _workflows()}
    assert names == {
        "notify-task-assigned", "notify-task-blocked", "notify-qa-verdict",
        "notify-approval-requested", "notify-approval-decided",
        "notify-task-done",
    }
    paths = [json.loads(p.read_text())["nodes"][0]["parameters"]["path"]
             for p in _workflows()]
    assert len(set(paths)) == len(paths), "webhook paths must be unique"
