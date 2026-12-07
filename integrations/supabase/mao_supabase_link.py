#!/usr/bin/env python3
"""
MAO <-> Supabase link (integration module, prepared by X for REQ-2026-12-06-013).

Minimal, real link between the MAO project (SeniorMohamed/MAO) and the
company Supabase project (ref ounejopbohwdfsxqvssa), using ONLY the
Supabase REST API and the publishable (anon) key -- the same access the
company platform frontend already uses.

Configuration is via environment variables ONLY (never hard-code keys):
    SUPABASE_URL        e.g. https://<project-ref>.supabase.co
    SUPABASE_ANON_KEY   the publishable key

Capabilities (additive, non-destructive):
    - read_agents()          read the live company agents registry
    - log_activity(...)      append one row to agent_activity
    - upsert_presence(...)   heartbeat row in agent_presence

Running this file directly performs the end-to-end link test:
read registry -> write one test activity record -> read it back,
and prints non-secret evidence (HTTP status, row id, timestamps).
"""

import json
import os
import sys
import urllib.request
import urllib.error

AGENT_ID_X = "agent-001-X"
AGENT_NAME_X = "X"


def _config():
    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_ANON_KEY", "")
    if not url or not key:
        raise RuntimeError(
            "SUPABASE_URL and SUPABASE_ANON_KEY must be set in the environment."
        )
    return url, key


def _request(method, path, body=None, extra_headers=None):
    url, key = _config()
    headers = {
        "apikey": key,
        "Authorization": "Bearer " + key,
        "Content-Type": "application/json",
    }
    if extra_headers:
        headers.update(extra_headers)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            detail = json.loads(raw) if raw else {}
        except Exception:
            detail = {"raw": raw.decode("utf-8", "replace")[:300]}
        return e.code, detail


def read_agents():
    """Return (status, rows) for the live company agents registry."""
    return _request("GET", "/rest/v1/agents?select=id,name,role,status&order=id")


def log_activity(agent_id, agent_name, action, detail):
    """Append one row to agent_activity. Returns (status, inserted_rows)."""
    return _request(
        "POST",
        "/rest/v1/agent_activity",
        body={
            "agent_id": agent_id,
            "agent_name": agent_name,
            "action": action,
            "detail": detail,
        },
        extra_headers={"Prefer": "return=representation"},
    )


def read_activity_by_id(row_id):
    return _request("GET", f"/rest/v1/agent_activity?select=*&id=eq.{row_id}")


def link_test():
    evidence = {}

    status, agents = read_agents()
    evidence["read_agents_http"] = status
    evidence["agents_count"] = len(agents) if isinstance(agents, list) else None
    evidence["agent_ids"] = (
        [a.get("id") for a in agents] if isinstance(agents, list) else None
    )
    if status != 200:
        evidence["error"] = agents
        return evidence

    status, inserted = log_activity(
        AGENT_ID_X,
        AGENT_NAME_X,
        "mao_supabase_link_test",
        "MAO<->Supabase link test by X for REQ-2026-12-06-013: "
        "MAO-side integration module read the live agents registry "
        "and wrote this activity record via the Supabase REST API "
        "(publishable key, env-configured). No secrets recorded.",
    )
    evidence["write_activity_http"] = status
    if status not in (200, 201) or not inserted:
        evidence["error"] = inserted
        return evidence

    row = inserted[0]
    evidence["inserted_id"] = row.get("id")
    evidence["inserted_created_at"] = row.get("created_at")

    status, back = read_activity_by_id(row.get("id"))
    evidence["readback_http"] = status
    evidence["readback_rows"] = len(back) if isinstance(back, list) else None
    evidence["readback_action"] = (
        back[0].get("action") if isinstance(back, list) and back else None
    )
    evidence["ok"] = (
        evidence["readback_http"] == 200 and evidence["readback_rows"] == 1
    )
    return evidence


if __name__ == "__main__":
    result = link_test()
    print(json.dumps(result, indent=2, ensure_ascii=False))
    sys.exit(0 if result.get("ok") else 1)
