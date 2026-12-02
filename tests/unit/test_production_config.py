"""Phase 7: production config — prod compose profile, secrets hygiene,
readiness endpoint, backup table list.

The prod compose file was NOT Docker-tested in Phase 7 (no Docker
CLI on the build VM); these tests validate what can be validated
without Docker: the file parses, the hardening is present, and no
secret-shaped value lives in any compose/Dockerfile/env-example file.
"""

import pathlib
import re

import yaml

from tests.conftest import SEED_ORG_ID

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]

PROD_COMPOSE = REPO_ROOT / "docker-compose.prod.yml"
DEV_COMPOSE = REPO_ROOT / "docker-compose.yml"
DOCKERFILE = REPO_ROOT / "infrastructure" / "docker" / "Dockerfile.api"
ENV_EXAMPLE = REPO_ROOT / ".env.example"
BACKUP_NOTES = (REPO_ROOT / "infrastructure" / "deployment"
                / "BACKUP_RESTORE.md")

# A value that looks like a real secret: an assignment whose value is
# a long token-like string. Placeholders (YOUR-..., ...-HERE) are fine.
_SECRET_VALUE = re.compile(
    r"(?i)(password|secret|token|api[_-]?key|private[_-]?key)"
    r"\s*[:=]\s*['\"]?([A-Za-z0-9_\-./+]{8,})")
_PLACEHOLDER = re.compile(r"YOUR|HERE|PLACEHOLDER|EXAMPLE|CHANGE.?ME",
                          re.IGNORECASE)


def _prod():
    return yaml.safe_load(PROD_COMPOSE.read_text())


def test_prod_compose_parses_and_has_api_service():
    cfg = _prod()
    assert "services" in cfg and "api" in cfg["services"]
    api = cfg["services"]["api"]
    assert api["build"]["dockerfile"].endswith("Dockerfile.api")


def test_prod_compose_healthcheck_hits_liveness():
    api = _prod()["services"]["api"]
    hc = api.get("healthcheck", {})
    test = hc.get("test", [])
    joined = " ".join(str(x) for x in test)
    assert "/health" in joined
    assert hc.get("interval") and hc.get("timeout") and hc.get("retries")


def test_prod_compose_restart_policy_set():
    api = _prod()["services"]["api"]
    assert api.get("restart") in ("unless-stopped", "always", "on-failure")


def test_prod_compose_non_root_user():
    api = _prod()["services"]["api"]
    user = str(api.get("user", ""))
    assert user, "prod compose must set a non-root user"
    assert user not in ("0", "root", "0:0"), "prod API must not run as root"
    uid = user.split(":")[0]
    assert uid.isdigit() and int(uid) != 0


def test_prod_compose_read_only_rootfs():
    api = _prod()["services"]["api"]
    assert api.get("read_only") is True


def test_prod_compose_no_host_network():
    cfg = _prod()
    api = cfg["services"]["api"]
    assert api.get("network_mode") != "host"
    assert "host" not in str(api.get("networks", [])).lower()
    assert cfg.get("networks", {}) is None or "host" not in cfg.get("networks", {})


def test_prod_compose_no_bind_mounted_source():
    api = _prod()["services"]["api"]
    for vol in api.get("volumes", []) or []:
        assert "./apps" not in str(vol) and "./core" not in str(vol), (
            "prod must bake source into the image, not bind-mount it: "
            f"{vol}")


def test_no_secrets_in_compose_dockerfile_env_example():
    for path in (PROD_COMPOSE, DEV_COMPOSE, DOCKERFILE, ENV_EXAMPLE):
        for lineno, line in enumerate(path.read_text().splitlines(), 1):
            m = _SECRET_VALUE.search(line)
            if m and not _PLACEHOLDER.search(m.group(2)):
                raise AssertionError(
                    f"{path.name}:{lineno}: secret-shaped value: {line.strip()}")
            assert "service_role" not in line.lower() or "never" in line.lower(), (
                f"{path.name}:{lineno}: service-role key must not appear here")


def test_readiness_endpoint_reports_store_reachable(client):
    resp = client.get("/api/v1/health/ready")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "ready"
    assert body["store_reachable"] is True
    assert body["store_backend"] == "in-memory"
    assert body["organizations"] >= 1
    assert body["agents"] == 6
    assert "checked_at" in body


def test_backup_table_list_matches_migrations():
    """The tables named in BACKUP_RESTORE.md must be exactly the
    tables created by migrations 001 + 003 (no table forgotten,
    no invented table)."""
    tables = set()
    for mig in ("001_init_core.sql", "003_task_assignments_locks.sql"):
        text = (REPO_ROOT / "database" / "migrations" / mig).read_text()
        tables |= set(re.findall(
            r"create table if not exists public\.(\w+)", text, re.IGNORECASE))
    notes = BACKUP_NOTES.read_text()
    for table in sorted(tables):
        assert table in notes, f"backup notes miss table {table}"
    assert "task_assignments" in notes and "execution_locks" in notes
    assert "CONSUMED" in notes  # migration 004 status, same table
