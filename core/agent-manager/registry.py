"""Agent Registry — canonical Phase 1 seed data (SPEC-1.0, S1 p.5 + S3 matrix).

Single source of truth for the six agent identities. The FastAPI app
(apps/api) and the SQL seeds (database/seeds) both derive from this file;
do not duplicate agent definitions elsewhere. IDs are deterministic
uuid5 values so the API, the seeds and the tests agree.

Rules from SPEC-1.0:
- Identity is independent of provider account: changing the account or
  model never changes agent_code, performance history or permissions.
- Agents are MOCK / INACTIVE in Phase 1: provider is recorded as "muse"
  but no provider session, token or credential exists anywhere.
- operational_status is operational only: IDLE / BUSY / UNAVAILABLE,
  derived from heartbeat + running tasks, never a substitute for a
  task state (the 10 task states live in the migrations, Phase 2).
- No secrets field exists on an agent record. Provider keys live in a
  server-side secret store and are referenced, never stored here.
"""

import re
import uuid

AGENT_CODE_RE = re.compile(r"^AGT-\d{3}$")

ORGANIZATION = {
    "id": "ea66e488-abf7-5321-85f5-8592bb0464a0",
    "name": "AI Company",
    "slug": "ai-company",
    "status": "active",
    "description": "Seed organization for local Phase 1 development. "
    "Real organization setup is a human decision at the Supabase/GitHub gate.",
}

DEPARTMENTS = [
    {"id": "a572a3b8-f4d4-58d5-9d36-594eaccc5603", "name": "Management",
     "description": "Company management and human interface."},
    {"id": "3dbc6af7-826a-5afe-9c93-c23167592ca3", "name": "Engineering",
     "description": "Software development."},
    {"id": "a30f9f83-366c-5b99-b6fb-e3942413f59b", "name": "Automation",
     "description": "Workflow automation and integrations."},
    {"id": "71afb33b-fd3f-591d-b918-b84a9337fe51", "name": "Data Engineering",
     "description": "Databases, schemas and data integrity."},
    {"id": "bc997863-21ae-5a1d-bc07-3f6477c5ac6d", "name": "Infrastructure",
     "description": "Deployment, servers, domains and health."},
    {"id": "01e4fcac-0f63-5bef-8cbe-052647b4a9cf", "name": "Quality Assurance",
     "description": "Testing and acceptance review."},
]

# capabilities use the closed vocabulary from SPEC-1.0 / 00101.docx §2.
# permissions: "allowed" is what the agent may do (always inside the
# governance level of the operation, S3); "forbidden" is never allowed.
# Boolean flags are the machine-readable form of the S3 matrix.
AGENTS = [
    {
        "id": "9a791f97-250d-5793-894e-a9f569b1dfd0",
        "agent_code": "AGT-001",
        "name": "Muse Admin",
        "department": "Management",
        "role": "Chief of Staff",
        "provider": "muse",
        "capabilities": ["planning", "task_proposal", "summarising",
                         "approval_request_drafting", "board_monitoring"],
        "permissions": {
            "allowed": ["propose_plans", "propose_tasks", "read_board",
                        "write_summaries", "draft_approval_requests",
                        "request_help_for_project"],
            "forbidden": ["assign_tasks", "execute_code", "execute_automation",
                          "modify_data", "approve_operations", "deploy",
                          "activate_workflows", "delete_data", "pay"],
            "can_assign": False, "can_execute": False, "can_approve": False,
            "deploy_production": False,
        },
        "operational_status": "IDLE",
    },
    {
        "id": "4ec69188-aef8-5144-84ab-e34a5aed1aa1",
        "agent_code": "AGT-002",
        "name": "Muse Coder",
        "department": "Engineering",
        "role": "Senior Software Engineer",
        "provider": "muse",
        "capabilities": ["code_generation", "code_review", "debugging", "testing"],
        "permissions": {
            "allowed": ["write_project_code", "run_tests",
                        "open_branches", "propose_merges"],
            "forbidden": ["deploy_to_server", "touch_production_database",
                          "build_live_automation", "self_merge_sensitive_branches",
                          "work_on_unassigned_project"],
            "can_assign": False, "can_execute": True, "can_approve": False,
            "deploy_production": False, "modify_database_schema": False,
        },
        "operational_status": "IDLE",
    },
    {
        "id": "d2cd05e1-8578-579e-b37c-56d9d8c93cea",
        "agent_code": "AGT-003",
        "name": "Muse n8n",
        "department": "Automation",
        "role": "Automation Engineer",
        "provider": "muse",
        "capabilities": ["workflow_building", "integration", "notification_templates",
                         "workflow_testing"],
        "permissions": {
            "allowed": ["build_disabled_workflows", "test_workflows_disabled",
                        "connect_systems_with_test_data", "prepare_notification_templates"],
            "forbidden": ["activate_any_workflow", "real_external_send_without_approval",
                          "modify_database", "decide_assignment_or_state"],
            "can_assign": False, "can_execute": True, "can_approve": False,
            "deploy_production": False, "activate_workflows": False,
        },
        "operational_status": "IDLE",
    },
    {
        "id": "a6561867-9e41-5f79-95c3-1f76e733bf62",
        "agent_code": "AGT-004",
        "name": "Muse DB",
        "department": "Data Engineering",
        "role": "Data Engineer",
        "provider": "muse",
        "capabilities": ["schema_design", "migrations", "data_integrity",
                         "read_queries", "integrity_reporting"],
        "permissions": {
            "allowed": ["design_schemas", "write_reversible_migrations",
                        "run_migrations_in_non_production", "authorised_read_queries",
                        "integrity_reports"],
            "forbidden": ["delete_data_or_tables_without_named_human_order",
                          "run_production_migration_without_approval",
                          "expose_real_data_in_example_reports"],
            "can_assign": False, "can_execute": True, "can_approve": False,
            "deploy_production": False, "delete_data": False,
        },
        "operational_status": "IDLE",
    },
    {
        "id": "ad4fe5c1-47f6-55d5-9095-df49b912e53e",
        "agent_code": "AGT-005",
        "name": "Muse Infra",
        "department": "Infrastructure",
        "role": "Infrastructure Engineer",
        "provider": "muse",
        "capabilities": ["deployment_preparation", "health_monitoring",
                         "backup", "certificates_domains", "deployment_planning"],
        "permissions": {
            "allowed": ["prepare_environments", "trial_deployments",
                        "monitor_health_certificates_domains",
                        "prepare_backups_and_deployment_plans"],
            "forbidden": ["deploy_unapproved_or_unreviewed_version",
                          "change_secrets_or_permissions",
                          "touch_projects_outside_assignment",
                          "deploy_production_without_level3_approval"],
            "can_assign": False, "can_execute": True, "can_approve": False,
            "deploy_production": False,
        },
        "operational_status": "IDLE",
    },
    {
        "id": "6f53f041-7488-53ca-9fa6-1c3930055935",
        "agent_code": "AGT-006",
        "name": "Muse QA",
        "department": "Quality Assurance",
        "role": "Quality Assurance Engineer",
        "provider": "muse",
        "capabilities": ["acceptance_testing", "output_review", "verdict",
                         "evidence_requests"],
        "permissions": {
            "allowed": ["read_any_output_and_task_context",
                        "run_acceptance_tests", "approve_or_rework_with_notes",
                        "request_additional_evidence"],
            "forbidden": ["modify_output_under_review", "fix_output_itself",
                          "review_work_it_participated_in", "close_task_finally",
                          "approve_sensitive_operation_for_human"],
            "can_assign": False, "can_execute": False, "can_approve": False,
            "deploy_production": False, "close_tasks": False,
        },
        "operational_status": "IDLE",
    },
]


def validate_agent_code(code: str) -> bool:
    """Agent codes are AGT- + exactly 3 digits (SPEC-1.0 S1)."""
    return bool(AGENT_CODE_RE.match(code or ""))


def is_valid_uuid(value: str) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError):
        return False
