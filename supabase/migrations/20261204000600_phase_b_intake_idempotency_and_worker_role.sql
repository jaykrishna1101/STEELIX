-- Migration: Phase B Grievance Intake Idempotency & Least-Privilege Backend Worker Role
-- Fixes:
-- 1. Durable caller idempotency for citizen / conversational / API grievance intake
-- 2. Dedicated restricted worker role (loksuno_service_worker) with NOINHERIT / NOBYPASSRLS
--    for open_backend_service_transaction so hackfusion_app never needs direct BYPASSRLS.

-- =============================================================================
-- 1. Caller Idempotency Table for Grievance Intake (Manual, AI Draft, API)
-- =============================================================================
CREATE TABLE IF NOT EXISTS app.grievance_intake_idempotency (
    actor_user_id uuid NOT NULL REFERENCES app.user_profiles(id) ON DELETE CASCADE,
    idempotency_key text NOT NULL,
    payload_sha256 text NOT NULL,
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    tracking_ref text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (actor_user_id, idempotency_key)
);

CREATE INDEX IF NOT EXISTS idx_grievance_intake_idempotency_grievance
    ON app.grievance_intake_idempotency (grievance_id);

REVOKE ALL ON TABLE app.grievance_intake_idempotency FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        EXECUTE 'REVOKE ALL ON TABLE app.grievance_intake_idempotency FROM anon';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        EXECUTE 'GRANT SELECT, INSERT ON TABLE app.grievance_intake_idempotency TO authenticated';
    END IF;
END
$$;

ALTER TABLE app.grievance_intake_idempotency ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_intake_idempotency FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS grievance_intake_idempotency_own_select ON app.grievance_intake_idempotency;
CREATE POLICY grievance_intake_idempotency_own_select ON app.grievance_intake_idempotency
    FOR SELECT TO authenticated
    USING (actor_user_id = app.current_actor_id());

DROP POLICY IF EXISTS grievance_intake_idempotency_own_insert ON app.grievance_intake_idempotency;
CREATE POLICY grievance_intake_idempotency_own_insert ON app.grievance_intake_idempotency
    FOR INSERT TO authenticated
    WITH CHECK (actor_user_id = app.current_actor_id());

-- =============================================================================
-- 2. Dedicated Restricted Backend Service Worker Role (loksuno_service_worker)
-- =============================================================================
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'loksuno_service_worker') THEN
        CREATE ROLE loksuno_service_worker NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOINHERIT;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hackfusion_app') THEN
        EXECUTE 'GRANT loksuno_service_worker TO hackfusion_app';
    END IF;
END
$$;

REVOKE ALL ON SCHEMA app, extensions FROM loksuno_service_worker;
GRANT USAGE ON SCHEMA app, extensions TO loksuno_service_worker;

-- Grant explicit least-privilege access on worker & system operational tables only.
DO $$
DECLARE
    tbl text;
    worker_tables text[] := ARRAY[
        'app.departments',
        'app.jurisdictions',
        'app.department_jurisdictions',
        'app.category_master',
        'app.department_sla_calendars',
        'app.holiday_calendars',
        'app.user_profiles',
        'app.staff_assignments',
        'app.platform_admins',
        'app.grievances',
        'app.grievance_private_details',
        'app.grievance_locations',
        'app.grievance_attachments',
        'app.grievance_status_history',
        'app.grievance_intake_idempotency',
        'app.open311_services',
        'app.open311_delivery_audit',
        'app.audit_events',
        'app.notifications',
        'app.notification_outbox',
        'app.workflow_runs',
        'app.workflow_jobs',
        'app.execution_events',
        'app.ai_assessments',
        'app.policy_decisions',
        'app.agent_templates',
        'app.agent_template_versions',
        'app.department_agents',
        'app.department_agent_revisions',
        'app.agent_tool_grants',
        'app.agent_connector_bindings',
        'app.department_ai_threads',
        'app.department_ai_runs',
        'app.department_ai_messages',
        'app.department_ai_checkpoints',
        'app.department_ai_checkpoint_blobs',
        'app.department_ai_checkpoint_writes',
        'app.department_ai_tool_invocations',
        'app.grievance_triage_runs',
        'app.department_ai_work_items',
        'app.ai_task_assignments',
        'app.ai_action_approvals',
        'app.department_mailbox_connections',
        'app.department_mailbox_secrets',
        'app.department_mailbox_oauth_states',
        'app.department_email_intake_items',
        'app.department_email_intake_attachments',
        'app.department_email_outbound',
        'app.department_knowledge_sources',
        'app.department_knowledge_chunks',
        'app.grievance_similarity_features',
        'app.incidents',
        'app.incident_grievance_links',
        'app.department_split_plans',
        'app.department_routing_overrides'
    ];
    rls_worker_tables text[] := ARRAY[
        'app.departments',
        'app.jurisdictions',
        'app.department_jurisdictions',
        'app.category_master',
        'app.department_sla_calendars',
        'app.holiday_calendars',
        'app.user_profiles',
        'app.staff_assignments',
        'app.platform_admins',
        'app.grievances',
        'app.grievance_private_details',
        'app.grievance_locations',
        'app.grievance_attachments',
        'app.grievance_status_history',
        'app.grievance_intake_idempotency',
        'app.open311_services',
        'app.open311_delivery_audit',
        'app.notifications',
        'app.notification_outbox',
        'app.workflow_runs',
        'app.workflow_jobs',
        'app.execution_events',
        'app.ai_assessments',
        'app.policy_decisions',
        'app.department_agents',
        'app.department_agent_revisions',
        'app.agent_tool_grants',
        'app.agent_connector_bindings',
        'app.department_ai_threads',
        'app.department_ai_runs',
        'app.department_ai_messages',
        'app.department_ai_tool_invocations',
        'app.grievance_triage_runs',
        'app.department_ai_work_items',
        'app.ai_task_assignments',
        'app.ai_action_approvals',
        'app.department_mailbox_connections',
        'app.department_mailbox_secrets',
        'app.department_mailbox_oauth_states',
        'app.department_email_intake_items',
        'app.department_email_intake_attachments',
        'app.department_email_outbound',
        'app.department_knowledge_sources',
        'app.department_knowledge_chunks',
        'app.grievance_similarity_features',
        'app.incidents',
        'app.incident_grievance_links',
        'app.department_split_plans',
        'app.department_routing_overrides'
    ];
BEGIN
    FOREACH tbl IN ARRAY worker_tables LOOP
        IF to_regclass(tbl) IS NOT NULL THEN
            EXECUTE format(
                'GRANT SELECT, INSERT, UPDATE ON TABLE %s TO loksuno_service_worker',
                tbl
            );
        END IF;
    END LOOP;

    -- Worker audit events must remain append-only (no UPDATE/DELETE).
    IF to_regclass('app.audit_events') IS NOT NULL THEN
        EXECUTE 'REVOKE UPDATE, DELETE ON TABLE app.audit_events FROM loksuno_service_worker';
    END IF;

    -- Worker may prune expired OAuth states and superseded knowledge chunks.
    IF to_regclass('app.department_mailbox_oauth_states') IS NOT NULL THEN
        EXECUTE 'GRANT DELETE ON TABLE app.department_mailbox_oauth_states TO loksuno_service_worker';
    END IF;
    IF to_regclass('app.department_knowledge_chunks') IS NOT NULL THEN
        EXECUTE 'GRANT DELETE ON TABLE app.department_knowledge_chunks TO loksuno_service_worker';
    END IF;

    FOREACH tbl IN ARRAY rls_worker_tables LOOP
        IF to_regclass(tbl) IS NOT NULL THEN
            EXECUTE format('DROP POLICY IF EXISTS backend_worker_scoped_access ON %s', tbl);
            EXECUTE format(
                'CREATE POLICY backend_worker_scoped_access ON %s FOR ALL TO loksuno_service_worker '
                'USING (current_setting(''app.execution_context'', true) = ''backend_worker'') '
                'WITH CHECK (current_setting(''app.execution_context'', true) = ''backend_worker'')',
                tbl
            );
        END IF;
    END LOOP;
END
$$;

-- Allow worker role to call canonical SECURITY DEFINER helpers.
GRANT EXECUTE ON FUNCTION app.append_audit_event(uuid, text, text, text, text, text, text, jsonb) TO loksuno_service_worker;
GRANT EXECUTE ON FUNCTION app.enqueue_grievance_classification_job(uuid, text) TO loksuno_service_worker;

-- =============================================================================
-- 3. Unified Staff Provisioning / Scoped Revocation RPC (Consolidates P6 & /admin)
-- =============================================================================
CREATE OR REPLACE FUNCTION app.admin_provision_staff_role(
    p_target_user_id uuid,
    p_department_id uuid,
    p_jurisdiction_id uuid,
    p_role text,
    p_action text
)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_dept_code text;
    v_juris_code text;
    v_assignment_id uuid;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL OR (
        NOT app.admin_is_active()
        AND NOT EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = v_actor_id AND sa.is_active = true AND sa.role = 'admin'
        )
    ) THEN
        RAISE EXCEPTION 'Active system or platform administrator access required.'
            USING ERRCODE = '42501';
    END IF;

    IF p_action = 'REVOKE' THEN
        IF p_department_id IS NULL THEN
            RAISE EXCEPTION 'Scoped staff revocation requires a target department_id.'
                USING ERRCODE = '22023';
        END IF;

        UPDATE app.staff_assignments
        SET is_active = false,
            updated_at = now()
        WHERE user_id = p_target_user_id
          AND department_id = p_department_id
          AND is_active = true
          AND (p_jurisdiction_id IS NULL OR jurisdiction_id = p_jurisdiction_id)
        RETURNING id INTO v_assignment_id;

        RETURN v_assignment_id;
    END IF;

    IF p_role NOT IN ('officer', 'supervisor', 'admin') THEN
        RAISE EXCEPTION 'Invalid staff role: %', p_role USING ERRCODE = '22023';
    END IF;
    IF p_department_id IS NULL THEN
        RAISE EXCEPTION 'Staff role provisioning requires department_id.' USING ERRCODE = '22023';
    END IF;
    IF p_role = 'officer' AND p_jurisdiction_id IS NULL THEN
        RAISE EXCEPTION 'Officer role assignment requires jurisdiction_id.' USING ERRCODE = '22023';
    END IF;

    SELECT source_department_id INTO v_dept_code
    FROM app.departments
    WHERE id = p_department_id;
    IF v_dept_code IS NULL THEN
        RAISE EXCEPTION 'Unknown department_id: %', p_department_id USING ERRCODE = '22023';
    END IF;

    IF p_jurisdiction_id IS NOT NULL THEN
        SELECT jurisdiction_code INTO v_juris_code
        FROM app.jurisdictions
        WHERE id = p_jurisdiction_id;
        IF v_juris_code IS NULL THEN
            RAISE EXCEPTION 'Unknown jurisdiction_id: %', p_jurisdiction_id USING ERRCODE = '22023';
        END IF;
    END IF;

    RETURN app.provision_staff_assignment(
        p_target_user_id,
        v_dept_code,
        v_juris_code,
        p_role,
        v_actor_id
    );
END;
$$;

REVOKE ALL ON FUNCTION app.admin_provision_staff_role(uuid, uuid, uuid, text, text) FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        EXECUTE 'REVOKE ALL ON FUNCTION app.admin_provision_staff_role(uuid, uuid, uuid, text, text) FROM anon';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        EXECUTE 'GRANT EXECUTE ON FUNCTION app.admin_provision_staff_role(uuid, uuid, uuid, text, text) TO authenticated';
    END IF;
END
$$;
GRANT EXECUTE ON FUNCTION app.admin_provision_staff_role(uuid, uuid, uuid, text, text) TO loksuno_service_worker;
