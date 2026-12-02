-- =============================================================================
-- AI Company — Seed 001: registry (organization + departments + 6 agents)
-- Source: core/agent-manager/registry.py (single source of truth).
-- These are MOCK / INACTIVE agents: a provider name is recorded, but no
-- provider session, token or credential exists anywhere in this repo.
-- SQL ONLY — run manually after a human creates a Supabase project.
-- Idempotent: ON CONFLICT DO NOTHING, safe to re-run.
-- =============================================================================

insert into public.organizations (id, name, slug, status, description)
values (
  'ea66e488-abf7-5321-85f5-8592bb0464a0',
  'AI Company', 'ai-company', 'active',
  'Seed organization for local Phase 1 development.'
) on conflict (id) do nothing;

insert into public.departments (id, organization_id, name, description) values
  ('a572a3b8-f4d4-58d5-9d36-594eaccc5603', 'ea66e488-abf7-5321-85f5-8592bb0464a0', 'Management', 'Company management and human interface.'),
  ('3dbc6af7-826a-5afe-9c93-c23167592ca3', 'ea66e488-abf7-5321-85f5-8592bb0464a0', 'Engineering', 'Software development.'),
  ('a30f9f83-366c-5b99-b6fb-e3942413f59b', 'ea66e488-abf7-5321-85f5-8592bb0464a0', 'Automation', 'Workflow automation and integrations.'),
  ('71afb33b-fd3f-591d-b918-b84a9337fe51', 'ea66e488-abf7-5321-85f5-8592bb0464a0', 'Data Engineering', 'Databases, schemas and data integrity.'),
  ('bc997863-21ae-5a1d-bc07-3f6477c5ac6d', 'ea66e488-abf7-5321-85f5-8592bb0464a0', 'Infrastructure', 'Deployment, servers, domains and health.'),
  ('01e4fcac-0f63-5bef-8cbe-052647b4a9cf', 'ea66e488-abf7-5321-85f5-8592bb0464a0', 'Quality Assurance', 'Testing and acceptance review.')
on conflict (id) do nothing;

insert into public.agents
  (id, organization_id, agent_code, name, department, role, provider,
   capabilities, permissions, configuration, operational_status, last_seen_at)
values
  ('9a791f97-250d-5793-894e-a9f569b1dfd0', 'ea66e488-abf7-5321-85f5-8592bb0464a0',
   'AGT-001', 'Muse Admin', 'Management', 'Chief of Staff', 'muse',
   '["planning", "task_proposal", "summarising", "approval_request_drafting", "board_monitoring"]'::jsonb,
   '{"allowed": ["propose_plans", "propose_tasks", "read_board", "write_summaries", "draft_approval_requests", "request_help_for_project"], "forbidden": ["assign_tasks", "execute_code", "execute_automation", "modify_data", "approve_operations", "deploy", "activate_workflows", "delete_data", "pay"], "can_assign": false, "can_execute": false, "can_approve": false, "deploy_production": false}'::jsonb,
   '{}'::jsonb, 'IDLE', null),
  ('4ec69188-aef8-5144-84ab-e34a5aed1aa1', 'ea66e488-abf7-5321-85f5-8592bb0464a0',
   'AGT-002', 'Muse Coder', 'Engineering', 'Senior Software Engineer', 'muse',
   '["code_generation", "code_review", "debugging", "testing"]'::jsonb,
   '{"allowed": ["write_project_code", "run_tests", "open_branches", "propose_merges"], "forbidden": ["deploy_to_server", "touch_production_database", "build_live_automation", "self_merge_sensitive_branches", "work_on_unassigned_project"], "can_assign": false, "can_execute": true, "can_approve": false, "deploy_production": false, "modify_database_schema": false}'::jsonb,
   '{}'::jsonb, 'IDLE', null),
  ('d2cd05e1-8578-579e-b37c-56d9d8c93cea', 'ea66e488-abf7-5321-85f5-8592bb0464a0',
   'AGT-003', 'Muse n8n', 'Automation', 'Automation Engineer', 'muse',
   '["workflow_building", "integration", "notification_templates", "workflow_testing"]'::jsonb,
   '{"allowed": ["build_disabled_workflows", "test_workflows_disabled", "connect_systems_with_test_data", "prepare_notification_templates"], "forbidden": ["activate_any_workflow", "real_external_send_without_approval", "modify_database", "decide_assignment_or_state"], "can_assign": false, "can_execute": true, "can_approve": false, "deploy_production": false, "activate_workflows": false}'::jsonb,
   '{}'::jsonb, 'IDLE', null),
  ('a6561867-9e41-5f79-95c3-1f76e733bf62', 'ea66e488-abf7-5321-85f5-8592bb0464a0',
   'AGT-004', 'Muse DB', 'Data Engineering', 'Data Engineer', 'muse',
   '["schema_design", "migrations", "data_integrity", "read_queries", "integrity_reporting"]'::jsonb,
   '{"allowed": ["design_schemas", "write_reversible_migrations", "run_migrations_in_non_production", "authorised_read_queries", "integrity_reports"], "forbidden": ["delete_data_or_tables_without_named_human_order", "run_production_migration_without_approval", "expose_real_data_in_example_reports"], "can_assign": false, "can_execute": true, "can_approve": false, "deploy_production": false, "delete_data": false}'::jsonb,
   '{}'::jsonb, 'IDLE', null),
  ('ad4fe5c1-47f6-55d5-9095-df49b912e53e', 'ea66e488-abf7-5321-85f5-8592bb0464a0',
   'AGT-005', 'Muse Infra', 'Infrastructure', 'Infrastructure Engineer', 'muse',
   '["deployment_preparation", "health_monitoring", "backup", "certificates_domains", "deployment_planning"]'::jsonb,
   '{"allowed": ["prepare_environments", "trial_deployments", "monitor_health_certificates_domains", "prepare_backups_and_deployment_plans"], "forbidden": ["deploy_unapproved_or_unreviewed_version", "change_secrets_or_permissions", "touch_projects_outside_assignment", "deploy_production_without_level3_approval"], "can_assign": false, "can_execute": true, "can_approve": false, "deploy_production": false}'::jsonb,
   '{}'::jsonb, 'IDLE', null),
  ('6f53f041-7488-53ca-9fa6-1c3930055935', 'ea66e488-abf7-5321-85f5-8592bb0464a0',
   'AGT-006', 'Muse QA', 'Quality Assurance', 'Quality Assurance Engineer', 'muse',
   '["acceptance_testing", "output_review", "verdict", "evidence_requests"]'::jsonb,
   '{"allowed": ["read_any_output_and_task_context", "run_acceptance_tests", "approve_or_rework_with_notes", "request_additional_evidence"], "forbidden": ["modify_output_under_review", "fix_output_itself", "review_work_it_participated_in", "close_task_finally", "approve_sensitive_operation_for_human"], "can_assign": false, "can_execute": false, "can_approve": false, "deploy_production": false, "close_tasks": false}'::jsonb,
   '{}'::jsonb, 'IDLE', null)
on conflict (organization_id, agent_code) do nothing;
