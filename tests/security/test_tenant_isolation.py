"""Tenant isolation at the edge + no secrets anywhere in the code."""

import pathlib

from tests.conftest import SEED_ORG_ID


def test_missing_tenant_header_is_401(client):
    resp = client.get("/api/v1/agents")
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "UNAUTHENTICATED"


def test_unknown_tenant_sees_nothing(client):
    headers = {"X-Organization-Id": "00000000-0000-0000-0000-000000000000"}
    assert client.get("/api/v1/agents", headers=headers).json()["items"] == []
    assert client.get("/api/v1/organizations", headers=headers).json()["items"] == []
    resp = client.get(f"/api/v1/organizations/{SEED_ORG_ID}", headers=headers)
    assert resp.status_code == 404


def test_no_secrets_in_repo_code():
    root = pathlib.Path(__file__).resolve().parents[2]
    scanned = []
    # Shipped code + SQL only. The test files themselves define the
    # forbidden-needle lists, so scanning tests/ would flag the tests.
    for sub in ("apps", "core", "database"):
        scanned += list((root / sub).rglob("*.py"))
        scanned += list((root / sub).rglob("*.sql"))
    scanned += [root / ".env.example", root / "docker-compose.yml"]
    hits = []
    for path in scanned:
        text = path.read_text(encoding="utf-8", errors="ignore").lower()
        # NOTE: no "sk-" needle — it false-positives on "TSK-" display IDs.
        for needle in ("service_role", "supabase_service", "api_key=",
                       "password="):
            if needle in text:
                hits.append(f"{path.relative_to(root)}: {needle}")
    assert hits == [], hits
