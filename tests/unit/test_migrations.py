"""Migration SQL parse checks (no database is ever touched).

These tests read the SQL files and verify the frozen shape from
SPEC-1.0 S5: 11 tables (Phase 1 core 9 + Phase 2 task_assignments and
execution_locks), the 10 task states, RLS on every table,
mandatory indexes, idempotency, and no credentials in SQL.
"""

import pathlib
import re

MIGRATIONS = pathlib.Path(__file__).resolve().parents[2] / "database" / "migrations"
SEEDS = pathlib.Path(__file__).resolve().parents[2] / "database" / "seeds"

EXPECTED_TABLES = {
    "organizations", "departments", "organization_members", "agents",
    "projects", "tasks", "task_dependencies", "activity_log", "approvals",
    # Phase 2 (003): pulled forward from SPEC-1.0 S5 degree 3.
    "task_assignments", "execution_locks",
}

TASK_STATES = {
    "NEW", "READY", "ASSIGNED", "IN_PROGRESS", "BLOCKED",
    "IN_QA_REVIEW", "AWAITING_APPROVAL", "REWORK", "DONE", "CANCELLED",
}


def _sql(*paths):
    text = ""
    for p in paths:
        text += p.read_text(encoding="utf-8") + "\n"
    return text


def _migration_sql():
    return _sql(*sorted(MIGRATIONS.glob("*.sql")))


def test_all_eleven_tables_created():
    sql = _migration_sql()
    created = set(re.findall(r"create table if not exists public\.(\w+)", sql))
    assert created == EXPECTED_TABLES, f"missing={EXPECTED_TABLES - created} extra={created - EXPECTED_TABLES}"


def test_task_states_are_exactly_the_ten():
    sql = _migration_sql()
    m = re.search(r"create table if not exists public\.tasks \((.*?)\n\);", sql, re.S)
    assert m, "tasks table not found"
    states = set(re.findall(r"'([A-Z_]+)'", m.group(1)))
    assert TASK_STATES <= states, f"missing states: {TASK_STATES - states}"
    assert states == TASK_STATES, f"unexpected states: {states - TASK_STATES}"


def test_rls_enabled_on_every_table():
    sql = _migration_sql()
    for table in EXPECTED_TABLES:
        assert re.search(rf"alter table public\.{table} enable row level security", sql), table
    assert "activity_log_tenant_select" in sql
    assert "activity_log_tenant_insert" in sql
    # Append-only log: no UPDATE/DELETE policy for activity_log.
    assert not re.search(r"create policy \w+ on public\.activity_log\s+for (update|delete)",
                         sql)


def test_mandatory_indexes_present():
    sql = _migration_sql()
    for name in ("tasks_queue_idx", "events_task_idx", "agents_status_idx",
                 "activity_log_idempotency_idx"):
        assert name in sql, name


def test_unique_agent_code_per_org_and_idempotency_index():
    sql = _migration_sql()
    assert "unique (organization_id, agent_code)" in sql
    assert "where idempotency_key is not null" in sql


def test_no_credentials_in_sql():
    sql = _migration_sql() + _sql(*sorted(SEEDS.glob("*.sql")))
    lowered = sql.lower()
    for forbidden in ("service_role", "supabase_service", "api_key", "password =",
                      "bearer "):
        assert forbidden not in lowered, forbidden
    # Seeds contain the 6 agents, all IDLE, no sessions.
    assert sql.count("AGT-00") >= 6
    assert "'IDLE'" in sql


def test_seed_matches_registry_uuids():
    import importlib.util
    reg_path = pathlib.Path(__file__).resolve().parents[2] / "core" / "agent-manager" / "registry.py"
    spec = importlib.util.spec_from_file_location("registry_check", reg_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    seed_sql = _sql(SEEDS / "001_seed_registry.sql")
    assert mod.ORGANIZATION["id"] in seed_sql
    for agent in mod.AGENTS:
        assert agent["id"] in seed_sql, agent["agent_code"]
        assert agent["agent_code"] in seed_sql
    for dept in mod.DEPARTMENTS:
        assert dept["id"] in seed_sql, dept["name"]
