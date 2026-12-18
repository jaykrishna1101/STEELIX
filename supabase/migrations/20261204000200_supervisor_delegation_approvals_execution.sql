-- Phase 4: Work Item Employee Execution, Supervisor Task Delegation Trees, and Human Action Approvals

-- -----------------------------------------------------------------------------
-- 1. Extend app.department_ai_runs & app.department_ai_work_items for durable execution
-- -----------------------------------------------------------------------------
ALTER TABLE app.department_ai_runs
    ALTER COLUMN thread_id DROP NOT NULL;

ALTER TABLE app.department_ai_runs
    ADD COLUMN IF NOT EXISTS run_kind text NOT NULL DEFAULT 'officer_chat'
        CHECK (run_kind IN ('officer_chat', 'work_item_execution', 'supervisor_root', 'delegated_task')),
    ADD COLUMN IF NOT EXISTS work_item_id uuid NULL REFERENCES app.department_ai_work_items(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS assignment_id uuid NULL;

ALTER TABLE app.department_ai_work_items
    ADD COLUMN IF NOT EXISTS employee_run_id uuid NULL REFERENCES app.department_ai_runs(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    ADD COLUMN IF NOT EXISTS result_summary text NULL,
    ADD COLUMN IF NOT EXISTS error_code text NULL,
    ADD COLUMN IF NOT EXISTS error_detail text NULL,
    ADD COLUMN IF NOT EXISTS started_at timestamptz NULL,
    ADD COLUMN IF NOT EXISTS completed_at timestamptz NULL;

DO $$
DECLARE
    v_con text;
BEGIN
    SELECT c.conname INTO v_con
    FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE n.nspname = 'app'
      AND t.relname = 'department_ai_work_items'
      AND c.contype = 'c'
      AND pg_get_constraintdef(c.oid) LIKE '%QUEUED_FOR_EMPLOYEE%';
    IF v_con IS NOT NULL THEN
        EXECUTE format('ALTER TABLE app.department_ai_work_items DROP CONSTRAINT %I', v_con);
    END IF;
END $$;

ALTER TABLE app.department_ai_work_items
    ADD CONSTRAINT department_ai_work_items_status_check CHECK (
        status IN (
            'QUEUED_FOR_EMPLOYEE',
            'RUNNING',
            'WAITING_FOR_REVIEW',
            'COMPLETED',
            'FAILED',
            'BLOCKED_EMPLOYEE_UNAVAILABLE',
            'ACKNOWLEDGED_BY_STAFF',
            'HANDLED'
        )
    );

-- -----------------------------------------------------------------------------
-- 2. Durable Supervisor / Department Task Delegation Hierarchy (Ylar-ported semantics)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app.ai_task_assignments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    root_id uuid NOT NULL,
    parent_id uuid NULL REFERENCES app.ai_task_assignments(id) ON DELETE CASCADE,
    depth integer NOT NULL DEFAULT 0 CHECK (depth >= 0 AND depth <= 5),
    assignment_kind text NOT NULL CHECK (assignment_kind IN ('supervisor_root', 'department_work', 'consult')),
    grievance_id uuid NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    work_item_id uuid NULL REFERENCES app.department_ai_work_items(id) ON DELETE SET NULL,
    requester_user_id uuid NULL REFERENCES auth.users(id) ON DELETE SET NULL,
    requester_role text NOT NULL CHECK (requester_role IN ('supervisor', 'admin', 'officer', 'agent', 'system')),
    requester_department_id uuid NULL REFERENCES app.departments(id) ON DELETE SET NULL,
    target_department_id uuid NOT NULL REFERENCES app.departments(id) ON DELETE RESTRICT,
    target_jurisdiction_id uuid NULL REFERENCES app.jurisdictions(id) ON DELETE SET NULL,
    target_department_agent_id uuid NULL REFERENCES app.department_agents(id) ON DELETE SET NULL,
    pinned_revision_id uuid NULL REFERENCES app.department_agent_revisions(id) ON DELETE SET NULL,
    pinned_revision_number integer NULL,
    workflow_run_id uuid NOT NULL REFERENCES app.workflow_runs(id) ON DELETE CASCADE,
    workflow_job_id uuid NULL REFERENCES app.workflow_jobs(id) ON DELETE SET NULL,
    employee_run_id uuid NULL REFERENCES app.department_ai_runs(id) ON DELETE SET NULL,
    correlation_id uuid NOT NULL,
    idempotency_key text NOT NULL UNIQUE,
    brief text NOT NULL CHECK (length(trim(brief)) BETWEEN 1 AND 8000),
    allowed_scope jsonb NOT NULL DEFAULT '{}'::jsonb,
    status text NOT NULL DEFAULT 'queued' CHECK (
        status IN (
            'queued',
            'running',
            'waiting_children',
            'waiting_approval',
            'resume_due',
            'completed',
            'failed',
            'cancelled',
            'blocked'
        )
    ),
    outcome text NULL CHECK (
        outcome IS NULL OR outcome IN (
            'done',
            'needs_approval',
            'interrupted',
            'uncertain_outward',
            'budget_exhausted',
            'denied',
            'expired',
            'provider_error',
            'employee_unavailable',
            'cancelled'
        )
    ),
    outcome_detail text NULL,
    result_summary text NULL,
    executions integer NOT NULL DEFAULT 0 CHECK (executions >= 0),
    restarts integer NOT NULL DEFAULT 0 CHECK (restarts >= 0),
    max_depth integer NOT NULL DEFAULT 2 CHECK (max_depth >= 1 AND max_depth <= 5),
    max_children integer NOT NULL DEFAULT 5 CHECK (max_children >= 1 AND max_children <= 20),
    max_steps integer NOT NULL DEFAULT 8 CHECK (max_steps >= 1 AND max_steps <= 25),
    max_tool_calls integer NOT NULL DEFAULT 12 CHECK (max_tool_calls >= 1 AND max_tool_calls <= 50),
    timeout_seconds integer NOT NULL DEFAULT 45 CHECK (timeout_seconds >= 5 AND timeout_seconds <= 300),
    children_spawned integer NOT NULL DEFAULT 0 CHECK (children_spawned >= 0),
    started_at timestamptz NULL,
    last_activity_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_ai_task_assignments_root_depth
    ON app.ai_task_assignments (root_id, depth, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_ai_task_assignments_parent
    ON app.ai_task_assignments (parent_id, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_ai_task_assignments_target_dept_status
    ON app.ai_task_assignments (target_department_id, status, updated_at DESC);

DROP TRIGGER IF EXISTS trg_ai_task_assignments_touch ON app.ai_task_assignments;
CREATE TRIGGER trg_ai_task_assignments_touch
    BEFORE UPDATE ON app.ai_task_assignments
    FOR EACH ROW
    EXECUTE FUNCTION app.touch_department_ai_updated_at();

-- -----------------------------------------------------------------------------
-- 3. Durable Action Approval Queue (Exact Action, Target, Case Version & Expiry)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app.ai_action_approvals (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    assignment_id uuid NULL REFERENCES app.ai_task_assignments(id) ON DELETE CASCADE,
    work_item_id uuid NULL REFERENCES app.department_ai_work_items(id) ON DELETE SET NULL,
    run_id uuid NULL REFERENCES app.department_ai_runs(id) ON DELETE SET NULL,
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    department_id uuid NOT NULL REFERENCES app.departments(id) ON DELETE RESTRICT,
    jurisdiction_id uuid NULL REFERENCES app.jurisdictions(id) ON DELETE SET NULL,
    requesting_agent_id uuid NULL REFERENCES app.department_agents(id) ON DELETE SET NULL,
    requesting_revision_id uuid NULL REFERENCES app.department_agent_revisions(id) ON DELETE SET NULL,
    requested_by_user_id uuid NULL REFERENCES auth.users(id) ON DELETE SET NULL,
    tool_name text NOT NULL,
    action_type text NOT NULL CHECK (
        action_type IN (
            'PROPOSE_STATUS_TRANSITION',
            'PROPOSE_ASSIGNMENT',
            'DRAFT_CITIZEN_REPLY',
            'VERIFY_RESOLUTION',
            'CROSS_DEPT_DELEGATION'
        )
    ),
    target_table text NOT NULL DEFAULT 'app.grievances',
    target_id text NOT NULL,
    action_payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    action_digest text NOT NULL CHECK (length(action_digest) = 64),
    expected_case_version integer NOT NULL CHECK (expected_case_version >= 1),
    scope_snapshot jsonb NOT NULL DEFAULT '{}'::jsonb,
    rationale text NOT NULL DEFAULT '' CHECK (length(rationale) <= 1200),
    status text NOT NULL DEFAULT 'PENDING' CHECK (
        status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXPIRED', 'EXECUTED', 'FAILED')
    ),
    expires_at timestamptz NOT NULL,
    decided_by_user_id uuid NULL REFERENCES auth.users(id) ON DELETE SET NULL,
    decided_at timestamptz NULL,
    decision_note text NULL CHECK (decision_note IS NULL OR length(decision_note) <= 500),
    executed_at timestamptz NULL,
    execution_idempotency_key text NOT NULL UNIQUE,
    execution_result jsonb NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_ai_action_approvals_status_dept
    ON app.ai_action_approvals (status, department_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_ai_action_approvals_grievance
    ON app.ai_action_approvals (grievance_id, created_at DESC);

DROP TRIGGER IF EXISTS trg_ai_action_approvals_touch ON app.ai_action_approvals;
CREATE TRIGGER trg_ai_action_approvals_touch
    BEFORE UPDATE ON app.ai_action_approvals
    FOR EACH ROW
    EXECUTE FUNCTION app.touch_department_ai_updated_at();

-- Strict Staff/Admin-Only RLS (Citizens have zero access to internal agent assignments & approvals)
REVOKE ALL ON TABLE app.ai_task_assignments FROM PUBLIC, anon;
REVOKE ALL ON TABLE app.ai_action_approvals FROM PUBLIC, anon;
GRANT SELECT ON TABLE app.ai_task_assignments TO authenticated;
GRANT SELECT ON TABLE app.ai_action_approvals TO authenticated;

ALTER TABLE app.ai_task_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.ai_task_assignments FORCE ROW LEVEL SECURITY;
ALTER TABLE app.ai_action_approvals ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.ai_action_approvals FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS ai_task_assignments_staff_select ON app.ai_task_assignments;
CREATE POLICY ai_task_assignments_staff_select ON app.ai_task_assignments
    FOR SELECT TO authenticated
    USING (
        app.is_platform_admin(app.current_actor_id())
        OR EXISTS (
            SELECT 1
            FROM app.staff_assignments sa
            LEFT JOIN app.grievances g ON g.id = app.ai_task_assignments.grievance_id
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('officer', 'supervisor', 'admin')
              AND (
                  sa.department_id = app.ai_task_assignments.target_department_id
                  OR sa.department_id = app.ai_task_assignments.requester_department_id
              )
              AND (
                  sa.jurisdiction_id IS NULL
                  OR app.ai_task_assignments.target_jurisdiction_id IS NULL
                  OR sa.jurisdiction_id = app.ai_task_assignments.target_jurisdiction_id
              )
              AND (
                  g.id IS NULL
                  OR g.is_sensitive = false
                  OR sa.role = 'admin'
                  OR g.assigned_officer_id = sa.user_id
              )
        )
    );

DROP POLICY IF EXISTS ai_action_approvals_staff_select ON app.ai_action_approvals;
CREATE POLICY ai_action_approvals_staff_select ON app.ai_action_approvals
    FOR SELECT TO authenticated
    USING (
        app.is_platform_admin(app.current_actor_id())
        OR EXISTS (
            SELECT 1
            FROM app.grievances g
            JOIN app.staff_assignments sa
              ON sa.user_id = app.current_actor_id()
             AND sa.is_active = true
             AND sa.role IN ('officer', 'supervisor', 'admin')
             AND sa.department_id = app.ai_action_approvals.department_id
            WHERE g.id = app.ai_action_approvals.grievance_id
              AND (
                  sa.jurisdiction_id IS NULL
                  OR g.jurisdiction_id IS NULL
                  OR sa.jurisdiction_id = g.jurisdiction_id
              )
              AND (
                  g.is_sensitive = false
                  OR sa.role = 'admin'
                  OR g.assigned_officer_id = sa.user_id
              )
        )
    );

-- -----------------------------------------------------------------------------
-- 4. Atomic SECURITY DEFINER RPC: Claim Work Item for Pinned Employee Execution
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION app.claim_department_work_item_run(
    p_work_item_id uuid,
    p_idempotency_key text
)
RETURNS TABLE (
    claimed boolean,
    block_reason text,
    work_item_id uuid,
    grievance_id uuid,
    department_id uuid,
    employee_run_id uuid,
    department_agent_id uuid,
    published_revision_id uuid,
    published_revision_number integer,
    workflow_run_id uuid,
    workflow_job_id uuid,
    correlation_id uuid,
    config_snapshot jsonb
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_wi app.department_ai_work_items%ROWTYPE;
    v_g app.grievances%ROWTYPE;
    v_agent app.department_agents%ROWTYPE;
    v_rev app.department_agent_revisions%ROWTYPE;
    v_wf_run app.workflow_runs%ROWTYPE;
    v_existing_run app.department_ai_runs%ROWTYPE;
    v_run_id uuid;
    v_corr_id uuid;
    v_provider text;
    v_model text;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required.' USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_wi FROM app.department_ai_work_items wi WHERE wi.id = p_work_item_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Work item % not found.', p_work_item_id USING ERRCODE = 'P0002';
    END IF;

    SELECT * INTO v_g FROM app.grievances g WHERE g.id = v_wi.grievance_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Underlying grievance not found.' USING ERRCODE = 'P0002';
    END IF;

    IF v_g.citizen_user_id <> v_actor_id
       AND NOT app.is_platform_admin(v_actor_id)
       AND NOT EXISTS (
           SELECT 1 FROM app.staff_assignments sa
           WHERE sa.user_id = v_actor_id
             AND sa.is_active = true
             AND sa.role IN ('officer', 'supervisor', 'admin')
             AND sa.department_id = v_wi.department_id
             AND (sa.jurisdiction_id IS NULL OR v_g.jurisdiction_id IS NULL OR sa.jurisdiction_id = v_g.jurisdiction_id)
       )
       AND NOT (
           v_g.is_sensitive = false
           AND v_g.identity_hiding = false
           AND EXISTS (
               SELECT 1
               FROM app.ai_task_assignments a
               JOIN app.staff_assignments sa
                 ON sa.user_id = v_actor_id
                AND sa.is_active = true
                AND sa.role IN ('supervisor', 'admin')
                AND sa.department_id = a.requester_department_id
               WHERE a.work_item_id = v_wi.id
                 AND a.requester_user_id = v_actor_id
           )
       ) THEN
        RAISE EXCEPTION 'Not authorized to execute work item for this department.' USING ERRCODE = '42501';
    END IF;

    IF v_wi.employee_run_id IS NOT NULL THEN
        SELECT * INTO v_existing_run FROM app.department_ai_runs r WHERE r.id = v_wi.employee_run_id;
        IF FOUND AND v_existing_run.status IN ('completed', 'running', 'waiting_for_input') THEN
            SELECT * INTO v_rev FROM app.department_agent_revisions rev WHERE rev.id = v_existing_run.published_revision_id;
            RETURN QUERY SELECT
                false,
                'Work item already bound to existing run (' || v_existing_run.status || ').',
                v_wi.id,
                v_wi.grievance_id,
                v_wi.department_id,
                v_existing_run.id,
                v_existing_run.department_agent_id,
                v_existing_run.published_revision_id,
                v_existing_run.published_revision_number,
                v_existing_run.workflow_run_id,
                v_wi.workflow_job_id,
                v_existing_run.correlation_id,
                COALESCE(v_rev.config_snapshot, '{}'::jsonb);
            RETURN;
        END IF;
    END IF;

    SELECT * INTO v_agent FROM app.department_agents da WHERE da.department_id = v_wi.department_id FOR UPDATE;
    IF NOT FOUND THEN
        UPDATE app.department_ai_work_items
        SET status = 'BLOCKED_EMPLOYEE_UNAVAILABLE',
            blocked_reason = 'No department AI employee configured.'
        WHERE id = v_wi.id;
        RETURN QUERY SELECT false, 'EMPLOYEE_MISSING', v_wi.id, v_wi.grievance_id, v_wi.department_id,
            NULL::uuid, NULL::uuid, NULL::uuid, NULL::integer, v_wi.workflow_run_id, v_wi.workflow_job_id,
            gen_random_uuid(), '{}'::jsonb;
        RETURN;
    END IF;

    IF v_agent.status = 'paused' THEN
        UPDATE app.department_ai_work_items
        SET status = 'BLOCKED_EMPLOYEE_UNAVAILABLE',
            blocked_reason = 'Department AI employee is paused.'
        WHERE id = v_wi.id;
        RETURN QUERY SELECT false, 'EMPLOYEE_PAUSED', v_wi.id, v_wi.grievance_id, v_wi.department_id,
            NULL::uuid, v_agent.id, NULL::uuid, NULL::integer, v_wi.workflow_run_id, v_wi.workflow_job_id,
            gen_random_uuid(), '{}'::jsonb;
        RETURN;
    END IF;

    IF v_agent.active_published_revision_id IS NULL OR v_agent.status <> 'active' THEN
        UPDATE app.department_ai_work_items
        SET status = 'BLOCKED_EMPLOYEE_UNAVAILABLE',
            blocked_reason = 'Department AI employee has no active published revision.'
        WHERE id = v_wi.id;
        RETURN QUERY SELECT false, 'EMPLOYEE_UNPUBLISHED', v_wi.id, v_wi.grievance_id, v_wi.department_id,
            NULL::uuid, v_agent.id, NULL::uuid, NULL::integer, v_wi.workflow_run_id, v_wi.workflow_job_id,
            gen_random_uuid(), '{}'::jsonb;
        RETURN;
    END IF;

    IF v_agent.scope_mode = 'selected_jurisdictions'
       AND v_g.jurisdiction_id IS NOT NULL
       AND NOT (v_g.jurisdiction_id = ANY(v_agent.jurisdiction_ids)) THEN
        UPDATE app.department_ai_work_items
        SET status = 'BLOCKED_EMPLOYEE_UNAVAILABLE',
            blocked_reason = 'Grievance jurisdiction is outside published employee scope.'
        WHERE id = v_wi.id;
        RETURN QUERY SELECT false, 'EMPLOYEE_SCOPE_MISMATCH', v_wi.id, v_wi.grievance_id, v_wi.department_id,
            NULL::uuid, v_agent.id, v_agent.active_published_revision_id, NULL::integer, v_wi.workflow_run_id, v_wi.workflow_job_id,
            gen_random_uuid(), '{}'::jsonb;
        RETURN;
    END IF;

    SELECT * INTO v_rev FROM app.department_agent_revisions r WHERE r.id = v_agent.active_published_revision_id;
    SELECT * INTO v_wf_run FROM app.workflow_runs wr WHERE wr.id = v_wi.workflow_run_id;
    v_corr_id := COALESCE(v_wf_run.correlation_id, gen_random_uuid());
    v_provider := COALESCE(v_rev.config_snapshot->>'model_provider', v_agent.model_provider);
    v_model := COALESCE(v_rev.config_snapshot->>'model_name', v_agent.model_name);

    INSERT INTO app.department_ai_runs (
        thread_id, department_id, department_agent_id,
        published_revision_id, published_revision_number,
        workflow_run_id, workflow_job_id, correlation_id, actor_user_id,
        idempotency_key, status, model_provider, model_name,
        run_kind, work_item_id, started_at
    )
    VALUES (
        NULL, v_wi.department_id, v_agent.id,
        v_rev.id, v_rev.revision_number,
        v_wi.workflow_run_id, v_wi.workflow_job_id, v_corr_id, v_actor_id,
        p_idempotency_key, 'running', v_provider, v_model,
        'work_item_execution', v_wi.id, now()
    )
    RETURNING id INTO v_run_id;

    UPDATE app.department_ai_work_items
    SET status = 'RUNNING',
        department_agent_id = v_agent.id,
        pinned_revision_id = v_rev.id,
        employee_run_id = v_run_id,
        attempt_count = attempt_count + 1,
        blocked_reason = NULL,
        started_at = COALESCE(started_at, now()),
        error_code = NULL,
        error_detail = NULL
    WHERE id = v_wi.id;

    IF v_wi.workflow_job_id IS NOT NULL THEN
        UPDATE app.workflow_jobs
        SET status = 'LEASED',
            lease_owner = 'dept-employee-runtime',
            lease_until = now() + interval '2 minutes',
            attempt_count = attempt_count + 1,
            updated_at = now()
        WHERE id = v_wi.workflow_job_id;
    END IF;

    UPDATE app.workflow_runs
    SET status = 'RUNNING',
        started_at = COALESCE(started_at, now()),
        updated_at = now()
    WHERE id = v_wi.workflow_run_id;

    INSERT INTO app.execution_events (
        workflow_run_id, grievance_id, event_type, actor_kind, actor_id, correlation_id, safe_payload
    )
    VALUES (
        v_wi.workflow_run_id,
        v_wi.grievance_id,
        'department_employee.work_started',
        'agent',
        v_agent.id::text,
        v_corr_id,
        jsonb_build_object(
            'work_item_id', v_wi.id,
            'employee_run_id', v_run_id,
            'pinned_revision_id', v_rev.id,
            'revision_number', v_rev.revision_number
        )
    );

    RETURN QUERY SELECT
        true,
        NULL::text,
        v_wi.id,
        v_wi.grievance_id,
        v_wi.department_id,
        v_run_id,
        v_agent.id,
        v_rev.id,
        v_rev.revision_number,
        v_wi.workflow_run_id,
        v_wi.workflow_job_id,
        v_corr_id,
        v_rev.config_snapshot;
END;
$$;

-- -----------------------------------------------------------------------------
-- 5. Atomic SECURITY DEFINER RPC: Decide AI Action Approval (Duplicate/Stale/Policy Safe)
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION app.decide_ai_action_approval(
    p_approval_id uuid,
    p_decision text,
    p_decision_note text,
    p_expected_case_version integer DEFAULT NULL
)
RETURNS TABLE (
    approval_id uuid,
    status text,
    grievance_id uuid,
    department_id uuid,
    action_type text,
    tool_name text,
    expected_case_version integer,
    current_case_version integer,
    action_digest text,
    action_payload jsonb,
    assignment_id uuid,
    work_item_id uuid,
    run_id uuid
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_app app.ai_action_approvals%ROWTYPE;
    v_g app.grievances%ROWTYPE;
    v_agent app.department_agents%ROWTYPE;
    v_role text;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required.' USING ERRCODE = '42501';
    END IF;

    IF p_decision NOT IN ('approve', 'reject') THEN
        RAISE EXCEPTION 'Invalid approval decision: %', p_decision USING ERRCODE = '22023';
    END IF;

    SELECT * INTO v_app FROM app.ai_action_approvals a WHERE a.id = p_approval_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Approval request % not found.', p_approval_id USING ERRCODE = 'P0002';
    END IF;

    SELECT * INTO v_g FROM app.grievances g WHERE g.id = v_app.grievance_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Grievance not found.' USING ERRCODE = 'P0002';
    END IF;

    IF NOT app.is_platform_admin(v_actor_id) THEN
        SELECT sa.role INTO v_role
        FROM app.staff_assignments sa
        WHERE sa.user_id = v_actor_id
          AND sa.is_active = true
          AND sa.role IN ('supervisor', 'admin')
          AND sa.department_id = v_app.department_id
          AND (sa.jurisdiction_id IS NULL OR v_g.jurisdiction_id IS NULL OR sa.jurisdiction_id = v_g.jurisdiction_id)
        ORDER BY CASE sa.role WHEN 'admin' THEN 2 ELSE 1 END DESC
        LIMIT 1;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'Supervisor or admin authority for this department/jurisdiction is required.'
                USING ERRCODE = '42501';
        END IF;

        IF v_g.is_sensitive AND v_role <> 'admin' AND v_g.assigned_officer_id IS DISTINCT FROM v_actor_id THEN
            RAISE EXCEPTION 'Sensitive grievances require platform admin or assigned officer/supervisor approval.'
                USING ERRCODE = '42501';
        END IF;
    END IF;

    IF v_app.status <> 'PENDING' THEN
        RAISE EXCEPTION 'Approval already settled with status %; duplicate execution refused.', v_app.status
            USING ERRCODE = '40001';
    END IF;

    IF v_app.expires_at < now() THEN
        UPDATE app.ai_action_approvals
        SET status = 'EXPIRED', decided_by_user_id = v_actor_id, decided_at = now(),
            decision_note = COALESCE(NULLIF(trim(p_decision_note), ''), 'Approval expired before decision.')
        WHERE id = v_app.id;
        RAISE EXCEPTION 'Approval request has expired and cannot be executed.' USING ERRCODE = '40001';
    END IF;

    IF v_g.version <> v_app.expected_case_version
       OR (p_expected_case_version IS NOT NULL AND v_g.version <> p_expected_case_version) THEN
        UPDATE app.ai_action_approvals
        SET status = 'FAILED', decided_by_user_id = v_actor_id, decided_at = now(),
            decision_note = 'Case version changed since proposal.'
        WHERE id = v_app.id;
        RAISE EXCEPTION 'Stale case version: proposal expected %, current is %.',
            v_app.expected_case_version, v_g.version USING ERRCODE = '40001';
    END IF;

    -- Hard mandatory policy checks (sensitive cases cannot auto-close; grievances cannot auto-reject)
    IF v_app.action_type = 'PROPOSE_STATUS_TRANSITION' THEN
        IF v_g.is_sensitive AND COALESCE(v_app.action_payload->>'to_status', '') IN ('CLOSED', 'RESOLVED') THEN
            RAISE EXCEPTION 'Mandatory policy prohibits AI-initiated resolution/closure of sensitive grievances.'
                USING ERRCODE = '42501';
        END IF;
        IF COALESCE(v_app.action_payload->>'to_status', '') = 'REJECTED' THEN
            RAISE EXCEPTION 'Mandatory policy prohibits AI-initiated rejection of grievances.'
                USING ERRCODE = '42501';
        END IF;
    END IF;

    IF p_decision = 'approve' AND v_app.requesting_agent_id IS NOT NULL THEN
        SELECT * INTO v_agent FROM app.department_agents da WHERE da.id = v_app.requesting_agent_id;
        IF NOT FOUND OR v_agent.status <> 'active' OR v_agent.active_published_revision_id IS DISTINCT FROM v_app.requesting_revision_id THEN
            RAISE EXCEPTION 'Requesting AI employee is paused or revision changed; re-evaluation required.'
                USING ERRCODE = '40001';
        END IF;
    END IF;

    UPDATE app.ai_action_approvals
    SET status = CASE WHEN p_decision = 'approve' THEN 'APPROVED' ELSE 'REJECTED' END,
        decided_by_user_id = v_actor_id,
        decided_at = now(),
        decision_note = left(trim(p_decision_note), 500)
    WHERE id = v_app.id
    RETURNING * INTO v_app;

    RETURN QUERY SELECT
        v_app.id,
        v_app.status,
        v_app.grievance_id,
        v_app.department_id,
        v_app.action_type,
        v_app.tool_name,
        v_app.expected_case_version,
        v_g.version,
        v_app.action_digest,
        v_app.action_payload,
        v_app.assignment_id,
        v_app.work_item_id,
        v_app.run_id;
END;
$$;

REVOKE ALL ON FUNCTION app.claim_department_work_item_run(uuid, text) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.claim_department_work_item_run(uuid, text) TO authenticated;
REVOKE ALL ON FUNCTION app.decide_ai_action_approval(uuid, text, text, integer) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.decide_ai_action_approval(uuid, text, text, integer) TO authenticated;
