-- Phase 3: Database-Backed Grievance Classification, Policy Validation, Human Review & Department Employee Dispatch

CREATE TABLE IF NOT EXISTS app.grievance_triage_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    grievance_version integer NOT NULL DEFAULT 1 CHECK (grievance_version >= 1),
    workflow_run_id uuid NOT NULL REFERENCES app.workflow_runs(id) ON DELETE CASCADE,
    workflow_job_id uuid NULL REFERENCES app.workflow_jobs(id) ON DELETE SET NULL,
    correlation_id uuid NOT NULL,
    idempotency_key text NOT NULL UNIQUE,
    classification_status text NOT NULL CHECK (
        classification_status IN ('PENDING', 'VALIDATED', 'NEEDS_REVIEW', 'FAILED')
    ),
    provider_name text NULL,
    model_name text NULL,
    prompt_version text NOT NULL,
    catalogue_version text NOT NULL,
    policy_version text NOT NULL DEFAULT 'CATEGORY_MASTER_V1',
    recommended_category_id text NULL REFERENCES app.category_master(category_id),
    recommended_subcategory text NULL,
    recommended_department_id uuid NULL REFERENCES app.departments(id),
    recommended_department_code text NULL,
    recommended_jurisdiction_id uuid NULL REFERENCES app.jurisdictions(id),
    recommended_jurisdiction_code text NULL,
    recommended_priority text NULL CHECK (
        recommended_priority IS NULL OR recommended_priority IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')
    ),
    confidence numeric(4, 3) NULL CHECK (
        confidence IS NULL OR (confidence >= 0 AND confidence <= 1)
    ),
    confidence_band text NULL CHECK (
        confidence_band IS NULL OR confidence_band IN ('high', 'medium', 'low')
    ),
    rationale text NOT NULL DEFAULT '',
    uncertainty_reasons jsonb NOT NULL DEFAULT '[]'::jsonb,
    missing_details jsonb NOT NULL DEFAULT '[]'::jsonb,
    validation_outcome text NOT NULL CHECK (
        validation_outcome IN ('VALIDATED', 'INVALID_MAPPING', 'AMBIGUOUS', 'POLICY_RESTRICTED', 'PROVIDER_FAILURE')
    ),
    validation_errors jsonb NOT NULL DEFAULT '[]'::jsonb,
    requires_human_review boolean NOT NULL DEFAULT true,
    review_reasons jsonb NOT NULL DEFAULT '[]'::jsonb,
    dispatch_status text NOT NULL DEFAULT 'NOT_ELIGIBLE' CHECK (
        dispatch_status IN (
            'NOT_ELIGIBLE',
            'DISPATCHED_TO_EMPLOYEE',
            'EMPLOYEE_MISSING',
            'EMPLOYEE_UNPUBLISHED',
            'EMPLOYEE_PAUSED',
            'EMPLOYEE_SCOPE_MISMATCH',
            'FAILED'
        )
    ),
    target_department_agent_id uuid NULL REFERENCES app.department_agents(id) ON DELETE SET NULL,
    target_agent_revision_id uuid NULL REFERENCES app.department_agent_revisions(id) ON DELETE SET NULL,
    dispatched_work_item_id uuid NULL,
    human_review_status text NOT NULL DEFAULT 'NONE' CHECK (
        human_review_status IN ('NONE', 'PENDING', 'CONFIRMED', 'CORRECTED')
    ),
    reviewed_by_user_id uuid NULL REFERENCES app.user_profiles(id),
    reviewed_at timestamptz NULL,
    review_note text NULL,
    error_code text NULL,
    error_detail text NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.department_ai_work_items (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    triage_run_id uuid NULL REFERENCES app.grievance_triage_runs(id) ON DELETE CASCADE,
    department_id uuid NOT NULL REFERENCES app.departments(id) ON DELETE RESTRICT,
    department_agent_id uuid NULL REFERENCES app.department_agents(id) ON DELETE SET NULL,
    pinned_revision_id uuid NULL REFERENCES app.department_agent_revisions(id) ON DELETE SET NULL,
    workflow_run_id uuid NOT NULL REFERENCES app.workflow_runs(id) ON DELETE CASCADE,
    workflow_job_id uuid NULL REFERENCES app.workflow_jobs(id) ON DELETE SET NULL,
    jurisdiction_id uuid NULL REFERENCES app.jurisdictions(id),
    priority text NOT NULL CHECK (priority IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')),
    status text NOT NULL CHECK (
        status IN (
            'QUEUED_FOR_EMPLOYEE',
            'ACKNOWLEDGED_BY_STAFF',
            'HANDLED',
            'BLOCKED_EMPLOYEE_UNAVAILABLE'
        )
    ),
    blocked_reason text NULL,
    safe_summary text NOT NULL DEFAULT '',
    idempotency_key text NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE app.grievance_triage_runs
    DROP CONSTRAINT IF EXISTS fk_triage_dispatched_work_item;
ALTER TABLE app.grievance_triage_runs
    ADD CONSTRAINT fk_triage_dispatched_work_item
    FOREIGN KEY (dispatched_work_item_id) REFERENCES app.department_ai_work_items(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_triage_runs_grievance_created
    ON app.grievance_triage_runs (grievance_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_triage_runs_dept_review
    ON app.grievance_triage_runs (recommended_department_id, requires_human_review, human_review_status);
CREATE INDEX IF NOT EXISTS idx_dept_work_items_dept_status
    ON app.department_ai_work_items (department_id, status, created_at DESC);

DROP TRIGGER IF EXISTS trg_grievance_triage_runs_touch ON app.grievance_triage_runs;
CREATE TRIGGER trg_grievance_triage_runs_touch
    BEFORE UPDATE ON app.grievance_triage_runs
    FOR EACH ROW
    EXECUTE FUNCTION app.touch_department_ai_updated_at();

DROP TRIGGER IF EXISTS trg_dept_work_items_touch ON app.department_ai_work_items;
CREATE TRIGGER trg_dept_work_items_touch
    BEFORE UPDATE ON app.department_ai_work_items
    FOR EACH ROW
    EXECUTE FUNCTION app.touch_department_ai_updated_at();

-- Grants & strict staff-only RLS (citizens must NEVER read internal staff triage rationales/dispatch internals)
REVOKE ALL ON TABLE app.grievance_triage_runs FROM PUBLIC, anon;
REVOKE ALL ON TABLE app.department_ai_work_items FROM PUBLIC, anon;
GRANT SELECT ON TABLE app.grievance_triage_runs TO authenticated;
GRANT SELECT ON TABLE app.department_ai_work_items TO authenticated;

ALTER TABLE app.grievance_triage_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_triage_runs FORCE ROW LEVEL SECURITY;
ALTER TABLE app.department_ai_work_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_ai_work_items FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS triage_runs_staff_select ON app.grievance_triage_runs;
CREATE POLICY triage_runs_staff_select ON app.grievance_triage_runs
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM app.grievances g
            WHERE g.id = app.grievance_triage_runs.grievance_id
              AND (
                  app.is_platform_admin(app.current_actor_id())
                  OR EXISTS (
                      SELECT 1
                      FROM app.staff_assignments sa
                      WHERE sa.user_id = app.current_actor_id()
                        AND sa.is_active = true
                        AND sa.role IN ('officer', 'supervisor', 'admin')
                        AND sa.department_id IN (
                            g.department_id,
                            app.grievance_triage_runs.recommended_department_id
                        )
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
              )
        )
    );

DROP POLICY IF EXISTS dept_work_items_staff_select ON app.department_ai_work_items;
CREATE POLICY dept_work_items_staff_select ON app.department_ai_work_items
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
             AND sa.department_id = app.department_ai_work_items.department_id
            WHERE g.id = app.department_ai_work_items.grievance_id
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

-- =============================================================================
-- 1. Enqueue classification workflow job idempotently at grievance intake
-- =============================================================================
CREATE OR REPLACE FUNCTION app.enqueue_grievance_classification_job(
    p_grievance_id uuid,
    p_idempotency_key text
)
RETURNS TABLE (
    workflow_run_id uuid,
    workflow_job_id uuid,
    correlation_id uuid
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_grievance app.grievances%ROWTYPE;
    v_existing_job app.workflow_jobs%ROWTYPE;
    v_wf_run app.workflow_runs%ROWTYPE;
    v_corr_id uuid;
    v_wf_run_id uuid;
    v_wf_job_id uuid;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required.' USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_grievance FROM app.grievances g WHERE g.id = p_grievance_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Grievance % not found.', p_grievance_id USING ERRCODE = 'P0002';
    END IF;

    IF v_grievance.citizen_user_id <> v_actor_id
       AND NOT app.is_platform_admin(v_actor_id)
       AND NOT EXISTS (
           SELECT 1 FROM app.staff_assignments sa
           WHERE sa.user_id = v_actor_id
             AND sa.is_active = true
             AND sa.role IN ('officer', 'supervisor', 'admin')
             AND sa.department_id = v_grievance.department_id
       ) THEN
        RAISE EXCEPTION 'Not authorized to enqueue classification for this grievance.'
            USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_existing_job
    FROM app.workflow_jobs wj
    WHERE wj.idempotency_key = p_idempotency_key;

    IF FOUND THEN
        SELECT * INTO v_wf_run FROM app.workflow_runs wr WHERE wr.id = v_existing_job.workflow_run_id;
        RETURN QUERY SELECT v_wf_run.id, v_existing_job.id, v_wf_run.correlation_id;
        RETURN;
    END IF;

    v_corr_id := gen_random_uuid();

    INSERT INTO app.workflow_runs (
        grievance_id, workflow_name, status, correlation_id, started_at
    )
    VALUES (
        p_grievance_id, 'grievance_classification_and_dispatch', 'QUEUED', v_corr_id, now()
    )
    RETURNING id INTO v_wf_run_id;

    INSERT INTO app.workflow_jobs (
        job_type, grievance_id, workflow_run_id, idempotency_key, status, attempt_count
    )
    VALUES (
        'classify_and_route_grievance', p_grievance_id, v_wf_run_id, p_idempotency_key, 'PENDING', 0
    )
    RETURNING id INTO v_wf_job_id;

    INSERT INTO app.execution_events (
        workflow_run_id, grievance_id, event_type, actor_kind, actor_id, correlation_id, safe_payload
    )
    VALUES (
        v_wf_run_id,
        p_grievance_id,
        'grievance.classification_enqueued',
        'system',
        v_actor_id::text,
        v_corr_id,
        jsonb_build_object(
            'grievance_id', p_grievance_id,
            'workflow_job_id', v_wf_job_id,
            'idempotency_key', p_idempotency_key
        )
    );

    RETURN QUERY SELECT v_wf_run_id, v_wf_job_id, v_corr_id;
END;
$$;

-- =============================================================================
-- 2. Resolve department employee readiness & create work item inside DB
-- =============================================================================
CREATE OR REPLACE FUNCTION app.dispatch_grievance_to_department_employee_in_tx(
    p_grievance_id uuid,
    p_triage_run_id uuid,
    p_target_department_id uuid,
    p_workflow_run_id uuid,
    p_correlation_id uuid,
    p_actor_id uuid
)
RETURNS TABLE (
    dispatch_status text,
    target_agent_id uuid,
    target_revision_id uuid,
    work_item_id uuid,
    dispatch_job_id uuid
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_g app.grievances%ROWTYPE;
    v_agent app.department_agents%ROWTYPE;
    v_rev app.department_agent_revisions%ROWTYPE;
    v_scope_mode text;
    v_jur_ok boolean := true;
    v_disp_status text;
    v_work_status text;
    v_blocked_reason text := NULL;
    v_dispatch_idem text;
    v_job_id uuid := NULL;
    v_work_id uuid := NULL;
BEGIN
    SELECT * INTO v_g FROM app.grievances WHERE id = p_grievance_id;

    SELECT * INTO v_agent
    FROM app.department_agents da
    WHERE da.department_id = p_target_department_id;

    IF NOT FOUND THEN
        v_disp_status := 'EMPLOYEE_MISSING';
        v_work_status := 'BLOCKED_EMPLOYEE_UNAVAILABLE';
        v_blocked_reason := 'No AI employee has been configured for the responsible department.';
    ELSIF v_agent.active_published_revision_id IS NULL THEN
        v_disp_status := 'EMPLOYEE_UNPUBLISHED';
        v_work_status := 'BLOCKED_EMPLOYEE_UNAVAILABLE';
        v_blocked_reason := 'Department AI employee draft has not been published yet.';
    ELSIF v_agent.status <> 'active' THEN
        v_disp_status := 'EMPLOYEE_PAUSED';
        v_work_status := 'BLOCKED_EMPLOYEE_UNAVAILABLE';
        v_blocked_reason := format('Department AI employee is currently %s.', v_agent.status);
    ELSE
        SELECT * INTO v_rev
        FROM app.department_agent_revisions rev
        WHERE rev.id = v_agent.active_published_revision_id;

        v_scope_mode := COALESCE(v_rev.config_snapshot->>'scope_mode', 'department_all');
        IF v_scope_mode = 'selected_jurisdictions' AND v_g.jurisdiction_id IS NOT NULL THEN
            SELECT EXISTS (
                SELECT 1
                FROM jsonb_array_elements_text(
                    COALESCE(v_rev.config_snapshot->'jurisdiction_ids', '[]'::jsonb)
                ) AS jid(val)
                WHERE jid.val = v_g.jurisdiction_id::text
            ) INTO v_jur_ok;
        END IF;

        IF NOT v_jur_ok THEN
            v_disp_status := 'EMPLOYEE_SCOPE_MISMATCH';
            v_work_status := 'BLOCKED_EMPLOYEE_UNAVAILABLE';
            v_blocked_reason := 'Published department AI employee scope excludes this jurisdiction.';
        ELSE
            v_disp_status := 'DISPATCHED_TO_EMPLOYEE';
            v_work_status := 'QUEUED_FOR_EMPLOYEE';
        END IF;
    END IF;

    v_dispatch_idem := format(
        'dept-dispatch:%s:%s:v%s',
        p_grievance_id::text,
        p_target_department_id::text,
        v_g.version::text
    );

    INSERT INTO app.workflow_jobs (
        job_type, grievance_id, workflow_run_id, idempotency_key,
        status, attempt_count, last_error_code
    )
    VALUES (
        'department_employee_handle_grievance',
        p_grievance_id,
        p_workflow_run_id,
        v_dispatch_idem,
        CASE WHEN v_disp_status = 'DISPATCHED_TO_EMPLOYEE' THEN 'PENDING' ELSE 'FAILED' END,
        1,
        CASE WHEN v_disp_status = 'DISPATCHED_TO_EMPLOYEE' THEN NULL ELSE v_disp_status END
    )
    ON CONFLICT (idempotency_key) DO UPDATE
        SET status = EXCLUDED.status,
            last_error_code = EXCLUDED.last_error_code,
            attempt_count = app.workflow_jobs.attempt_count + 1,
            updated_at = now()
    RETURNING id INTO v_job_id;

    INSERT INTO app.department_ai_work_items (
        grievance_id, triage_run_id, department_id, department_agent_id,
        pinned_revision_id, workflow_run_id, workflow_job_id,
        jurisdiction_id, priority, status, blocked_reason, safe_summary, idempotency_key
    )
    VALUES (
        p_grievance_id,
        p_triage_run_id,
        p_target_department_id,
        v_agent.id,
        v_agent.active_published_revision_id,
        p_workflow_run_id,
        v_job_id,
        v_g.jurisdiction_id,
        v_g.priority,
        v_work_status,
        v_blocked_reason,
        format('Grievance %s routed to department workflow (%s).', v_g.tracking_ref, v_g.priority),
        v_dispatch_idem
    )
    ON CONFLICT (idempotency_key) DO UPDATE
        SET triage_run_id = EXCLUDED.triage_run_id,
            department_agent_id = EXCLUDED.department_agent_id,
            pinned_revision_id = EXCLUDED.pinned_revision_id,
            status = EXCLUDED.status,
            blocked_reason = EXCLUDED.blocked_reason,
            updated_at = now()
    RETURNING id INTO v_work_id;

    INSERT INTO app.execution_events (
        workflow_run_id, grievance_id, event_type, actor_kind, actor_id, correlation_id, safe_payload
    )
    VALUES (
        p_workflow_run_id,
        p_grievance_id,
        CASE WHEN v_disp_status = 'DISPATCHED_TO_EMPLOYEE'
             THEN 'department_ai.work_dispatched'
             ELSE 'department_ai.dispatch_blocked'
        END,
        'agent',
        COALESCE(v_agent.id::text, p_target_department_id::text),
        p_correlation_id,
        jsonb_strip_nulls(jsonb_build_object(
            'triage_run_id', p_triage_run_id,
            'department_id', p_target_department_id,
            'department_agent_id', v_agent.id,
            'pinned_revision_id', v_agent.active_published_revision_id,
            'work_item_id', v_work_id,
            'dispatch_status', v_disp_status,
            'blocked_reason', v_blocked_reason
        ))
    );

    RETURN QUERY SELECT v_disp_status, v_agent.id, v_agent.active_published_revision_id, v_work_id, v_job_id;
END;
$$;

-- =============================================================================
-- 3. Record Classification + Policy Decision + Dispatch/Review Atomically
-- =============================================================================
CREATE OR REPLACE FUNCTION app.record_grievance_triage_result(
    p_grievance_id uuid,
    p_idempotency_key text,
    p_classification_status text,
    p_provider_name text,
    p_model_name text,
    p_prompt_version text,
    p_catalogue_version text,
    p_recommended_category_id text,
    p_recommended_subcategory text,
    p_recommended_department_id uuid,
    p_recommended_department_code text,
    p_recommended_jurisdiction_id uuid,
    p_recommended_jurisdiction_code text,
    p_recommended_priority text,
    p_confidence numeric,
    p_confidence_band text,
    p_rationale text,
    p_uncertainty_reasons jsonb,
    p_missing_details jsonb,
    p_validation_outcome text,
    p_validation_errors jsonb,
    p_requires_human_review boolean,
    p_review_reasons jsonb,
    p_eligible_for_dispatch boolean,
    p_error_code text DEFAULT NULL,
    p_error_detail text DEFAULT NULL
)
RETURNS TABLE (
    triage_run_id uuid,
    dispatch_status text,
    work_item_id uuid,
    deduplicated boolean
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_g app.grievances%ROWTYPE;
    v_existing app.grievance_triage_runs%ROWTYPE;
    v_wf_run_id uuid;
    v_wf_job_id uuid;
    v_corr_id uuid;
    v_triage_id uuid;
    v_disp RECORD;
    v_final_dispatch text := 'NOT_ELIGIBLE';
    v_agent_id uuid := NULL;
    v_rev_id uuid := NULL;
    v_work_id uuid := NULL;
    v_review_required boolean := p_requires_human_review;
    v_review_reasons jsonb := COALESCE(p_review_reasons, '[]'::jsonb);
    v_human_status text := 'NONE';
    v_policy_cat_id text;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required.' USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_g FROM app.grievances WHERE id = p_grievance_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Grievance % not found.', p_grievance_id USING ERRCODE = 'P0002';
    END IF;

    IF v_g.citizen_user_id <> v_actor_id
       AND NOT app.is_platform_admin(v_actor_id)
       AND NOT EXISTS (
           SELECT 1 FROM app.staff_assignments sa
           WHERE sa.user_id = v_actor_id
             AND sa.is_active = true
             AND sa.role IN ('officer', 'supervisor', 'admin')
             AND sa.department_id = v_g.department_id
       ) THEN
        RAISE EXCEPTION 'Not authorized to classify this grievance.' USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_existing
    FROM app.grievance_triage_runs tr
    WHERE tr.idempotency_key = p_idempotency_key;

    IF FOUND THEN
        RETURN QUERY SELECT v_existing.id, v_existing.dispatch_status, v_existing.dispatched_work_item_id, true;
        RETURN;
    END IF;

    -- Enqueue or locate workflow_run/job for this triage key
    SELECT eq.workflow_run_id, eq.workflow_job_id, eq.correlation_id
    INTO v_wf_run_id, v_wf_job_id, v_corr_id
    FROM app.enqueue_grievance_classification_job(p_grievance_id, p_idempotency_key) eq;

    -- Authoritative policy checks always apply even if caller set p_requires_human_review false
    IF v_g.is_sensitive OR v_g.identity_hiding THEN
        v_review_required := true;
    END IF;

    v_policy_cat_id := COALESCE(
        CASE WHEN EXISTS (SELECT 1 FROM app.category_master c WHERE c.category_id = p_recommended_category_id)
             THEN p_recommended_category_id
             ELSE NULL
        END,
        v_g.category_id
    );

    INSERT INTO app.grievance_triage_runs (
        grievance_id, grievance_version, workflow_run_id, workflow_job_id,
        correlation_id, idempotency_key, classification_status,
        provider_name, model_name, prompt_version, catalogue_version, policy_version,
        recommended_category_id, recommended_subcategory,
        recommended_department_id, recommended_department_code,
        recommended_jurisdiction_id, recommended_jurisdiction_code,
        recommended_priority, confidence, confidence_band, rationale,
        uncertainty_reasons, missing_details, validation_outcome, validation_errors,
        requires_human_review, review_reasons, dispatch_status, human_review_status,
        error_code, error_detail
    )
    VALUES (
        p_grievance_id, v_g.version, v_wf_run_id, v_wf_job_id,
        v_corr_id, p_idempotency_key, p_classification_status,
        p_provider_name, p_model_name, p_prompt_version, p_catalogue_version, 'CATEGORY_MASTER_V1',
        CASE WHEN EXISTS (SELECT 1 FROM app.category_master c WHERE c.category_id = p_recommended_category_id)
             THEN p_recommended_category_id ELSE NULL END,
        p_recommended_subcategory,
        p_recommended_department_id, p_recommended_department_code,
        p_recommended_jurisdiction_id, p_recommended_jurisdiction_code,
        p_recommended_priority, p_confidence, p_confidence_band, left(COALESCE(p_rationale, ''), 1200),
        COALESCE(p_uncertainty_reasons, '[]'::jsonb), COALESCE(p_missing_details, '[]'::jsonb),
        p_validation_outcome, COALESCE(p_validation_errors, '[]'::jsonb),
        v_review_required, v_review_reasons, 'NOT_ELIGIBLE',
        CASE WHEN v_review_required THEN 'PENDING' ELSE 'NONE' END,
        p_error_code, left(p_error_detail, 600)
    )
    RETURNING id INTO v_triage_id;

    -- Safe non-private AI assessment projection
    INSERT INTO app.ai_assessments (
        grievance_id, workflow_run_id, assessment_kind, provider_name, model_name,
        suggested_category_id, suggested_priority, confidence, provenance_refs,
        safe_summary, redaction_verified
    )
    VALUES (
        p_grievance_id,
        v_wf_run_id,
        'department_classification_v3',
        COALESCE(p_provider_name, 'unconfigured'),
        COALESCE(p_model_name, 'unknown'),
        CASE WHEN EXISTS (SELECT 1 FROM app.category_master c WHERE c.category_id = p_recommended_category_id)
             THEN p_recommended_category_id ELSE NULL END,
        p_recommended_priority,
        p_confidence,
        jsonb_build_array(
            jsonb_build_object('prompt_version', p_prompt_version, 'catalogue_version', p_catalogue_version)
        ),
        left(COALESCE(p_rationale, p_validation_outcome), 500),
        true
    );

    -- Mandatory deterministic policy decision log
    INSERT INTO app.policy_decisions (
        grievance_id, category_id, policy_version,
        sensitive, identity_hiding, auto_resolution_allowed,
        requires_human_review, decision_outcome, decided_by_kind, reason_code
    )
    VALUES (
        p_grievance_id,
        v_policy_cat_id,
        'CATEGORY_MASTER_V1',
        v_g.is_sensitive,
        v_g.identity_hiding,
        v_g.auto_resolution_allowed,
        v_review_required,
        CASE WHEN p_classification_status = 'FAILED' THEN 'CLASSIFICATION_FAILED_HUMAN_REVIEW'
             WHEN v_review_required THEN 'ROUTED_TO_HUMAN_REVIEW'
             ELSE 'VALIDATED_FOR_DEPARTMENT_DISPATCH'
        END,
        'policy_engine',
        p_validation_outcome
    );

    IF p_eligible_for_dispatch AND NOT v_review_required AND p_recommended_department_id IS NOT NULL THEN
        SELECT * INTO v_disp
        FROM app.dispatch_grievance_to_department_employee_in_tx(
            p_grievance_id,
            v_triage_id,
            p_recommended_department_id,
            v_wf_run_id,
            v_corr_id,
            v_actor_id
        );
        v_final_dispatch := v_disp.dispatch_status;
        v_agent_id := v_disp.target_agent_id;
        v_rev_id := v_disp.target_revision_id;
        v_work_id := v_disp.work_item_id;

        IF v_final_dispatch <> 'DISPATCHED_TO_EMPLOYEE' THEN
            v_review_required := true;
            v_human_status := 'PENDING';
            v_review_reasons := v_review_reasons || jsonb_build_array(v_final_dispatch);
        END IF;
    ELSIF p_classification_status = 'FAILED' THEN
        v_final_dispatch := 'FAILED';
        v_human_status := 'PENDING';
    ELSE
        v_final_dispatch := 'NOT_ELIGIBLE';
        v_human_status := CASE WHEN v_review_required THEN 'PENDING' ELSE 'NONE' END;
    END IF;

    UPDATE app.grievance_triage_runs
    SET requires_human_review = v_review_required,
        review_reasons = v_review_reasons,
        dispatch_status = v_final_dispatch,
        target_department_agent_id = v_agent_id,
        target_agent_revision_id = v_rev_id,
        dispatched_work_item_id = v_work_id,
        human_review_status = v_human_status
    WHERE id = v_triage_id;

    -- Move SUBMITTED grievances needing review or blocked dispatch to TRIAGE_PENDING visibly
    IF (v_review_required OR v_final_dispatch <> 'DISPATCHED_TO_EMPLOYEE') AND v_g.status = 'SUBMITTED' THEN
        UPDATE app.grievances
        SET status = 'TRIAGE_PENDING',
            version = version + 1,
            updated_at = now()
        WHERE id = p_grievance_id;

        INSERT INTO app.grievance_status_history (
            grievance_id, from_status, to_status, changed_by_user_id, actor_kind, reason_code, safe_note
        )
        VALUES (
            p_grievance_id,
            'SUBMITTED',
            'TRIAGE_PENDING',
            v_actor_id,
            'agent',
            CASE WHEN p_classification_status = 'FAILED' THEN 'CLASSIFICATION_FAILED'
                 WHEN v_final_dispatch <> 'DISPATCHED_TO_EMPLOYEE' THEN v_final_dispatch
                 ELSE p_validation_outcome
            END,
            'Grievance queued in triage pending human review or department employee availability.'
        );
    END IF;

    UPDATE app.workflow_runs
    SET status = CASE WHEN p_classification_status = 'FAILED' THEN 'FAILED'
                      WHEN v_review_required THEN 'WAITING_HUMAN'
                      ELSE 'SUCCEEDED'
                 END,
        completed_at = CASE WHEN p_classification_status IN ('FAILED', 'VALIDATED') THEN now() ELSE NULL END,
        updated_at = now()
    WHERE id = v_wf_run_id;

    IF v_wf_job_id IS NOT NULL THEN
        UPDATE app.workflow_jobs
        SET status = CASE WHEN p_classification_status = 'FAILED' THEN 'FAILED' ELSE 'COMPLETED' END,
            attempt_count = attempt_count + 1,
            last_error_code = p_error_code,
            updated_at = now()
        WHERE id = v_wf_job_id;
    END IF;

    INSERT INTO app.execution_events (
        workflow_run_id, grievance_id, event_type, actor_kind, actor_id, correlation_id, safe_payload
    )
    VALUES (
        v_wf_run_id,
        p_grievance_id,
        CASE WHEN p_classification_status = 'FAILED' THEN 'grievance.classification_failed'
             WHEN v_review_required THEN 'grievance.classification_needs_review'
             ELSE 'grievance.classification_validated'
        END,
        'agent',
        COALESCE(p_model_name, 'classifier'),
        v_corr_id,
        jsonb_strip_nulls(jsonb_build_object(
            'triage_run_id', v_triage_id,
            'classification_status', p_classification_status,
            'validation_outcome', p_validation_outcome,
            'dispatch_status', v_final_dispatch,
            'catalogue_version', p_catalogue_version,
            'prompt_version', p_prompt_version,
            'requires_human_review', v_review_required,
            'error_code', p_error_code
        ))
    );

    PERFORM app.append_audit_event(
        p_grievance_id,
        'agent',
        'grievance.classified_and_evaluated',
        'app.grievance_triage_runs',
        v_triage_id::text,
        'CATEGORY_MASTER_V1',
        CASE WHEN p_classification_status = 'FAILED' THEN 'FAILED' ELSE 'SUCCEEDED' END,
        jsonb_strip_nulls(jsonb_build_object(
            'classification_status', p_classification_status,
            'validation_outcome', p_validation_outcome,
            'dispatch_status', v_final_dispatch,
            'recommended_category_id', p_recommended_category_id,
            'requires_human_review', v_review_required,
            'catalogue_version', p_catalogue_version
        ))
    );

    RETURN QUERY SELECT v_triage_id, v_final_dispatch, v_work_id, false;
END;
$$;

-- =============================================================================
-- 4. Staff Confirm or Correct Routing (Respects enforce_grievance_category_policy)
-- =============================================================================
CREATE OR REPLACE FUNCTION app.apply_grievance_routing_review(
    p_ref_or_id text,
    p_action text,
    p_category_id text,
    p_jurisdiction_id uuid,
    p_priority text,
    p_review_note text,
    p_expected_version integer DEFAULT NULL
)
RETURNS TABLE (
    grievance_id uuid,
    tracking_ref text,
    category_id text,
    department_id uuid,
    jurisdiction_id uuid,
    priority text,
    is_sensitive boolean,
    identity_hiding boolean,
    status text,
    version integer,
    dispatch_status text,
    work_item_id uuid
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_g app.grievances%ROWTYPE;
    v_cat app.category_master%ROWTYPE;
    v_jur app.jurisdictions%ROWTYPE;
    v_role text;
    v_latest_triage app.grievance_triage_runs%ROWTYPE;
    v_disp RECORD;
    v_corr_id uuid := gen_random_uuid();
    v_wf_run_id uuid;
    v_final_cat_id text;
    v_final_jur_id uuid;
    v_final_priority text;
    v_updated app.grievances%ROWTYPE;
    v_dept_jur_restricted boolean;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required.' USING ERRCODE = '42501';
    END IF;

    IF p_action NOT IN ('confirm', 'correct') THEN
        RAISE EXCEPTION 'Invalid routing action: %', p_action USING ERRCODE = '22023';
    END IF;

    BEGIN
        SELECT * INTO v_g FROM app.grievances g WHERE g.id = p_ref_or_id::uuid FOR UPDATE;
    EXCEPTION WHEN invalid_text_representation THEN
        SELECT * INTO v_g FROM app.grievances g WHERE upper(g.tracking_ref) = upper(trim(p_ref_or_id)) FOR UPDATE;
    END;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Grievance not found.' USING ERRCODE = 'P0002';
    END IF;

    IF p_expected_version IS NOT NULL AND v_g.version <> p_expected_version THEN
        RAISE EXCEPTION 'Version conflict: expected %, current is %.', p_expected_version, v_g.version
            USING ERRCODE = '40001';
    END IF;

    IF NOT app.is_platform_admin(v_actor_id) THEN
        SELECT sa.role INTO v_role
        FROM app.staff_assignments sa
        WHERE sa.user_id = v_actor_id
          AND sa.is_active = true
          AND sa.role IN ('officer', 'supervisor', 'admin')
          AND sa.department_id = v_g.department_id
          AND (sa.jurisdiction_id IS NULL OR v_g.jurisdiction_id IS NULL OR sa.jurisdiction_id = v_g.jurisdiction_id)
        ORDER BY CASE sa.role WHEN 'admin' THEN 3 WHEN 'supervisor' THEN 2 ELSE 1 END DESC
        LIMIT 1;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'Not authorized to review routing for this grievance.' USING ERRCODE = '42501';
        END IF;

        IF v_g.is_sensitive AND v_role <> 'admin' AND v_g.assigned_officer_id IS DISTINCT FROM v_actor_id THEN
            RAISE EXCEPTION 'Sensitive grievances can only be re-routed by assigned officer or admin.'
                USING ERRCODE = '42501';
        END IF;
    ELSE
        v_role := 'admin';
    END IF;

    v_final_cat_id := COALESCE(NULLIF(trim(p_category_id), ''), v_g.category_id);
    v_final_jur_id := COALESCE(p_jurisdiction_id, v_g.jurisdiction_id);

    SELECT * INTO v_cat FROM app.category_master WHERE category_id = v_final_cat_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Unknown category_id: %', v_final_cat_id USING ERRCODE = '22023';
    END IF;

    IF v_final_jur_id IS NOT NULL THEN
        SELECT * INTO v_jur FROM app.jurisdictions WHERE id = v_final_jur_id;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Unknown jurisdiction_id: %', v_final_jur_id USING ERRCODE = '22023';
        END IF;
        SELECT EXISTS (
            SELECT 1 FROM app.department_jurisdictions dj WHERE dj.department_id = v_cat.responsible_department_id
        ) INTO v_dept_jur_restricted;
        IF v_dept_jur_restricted AND NOT EXISTS (
            SELECT 1 FROM app.department_jurisdictions dj
            WHERE dj.department_id = v_cat.responsible_department_id
              AND dj.jurisdiction_id = v_final_jur_id
        ) THEN
            RAISE EXCEPTION 'Jurisdiction % does not cover department %.', v_jur.jurisdiction_code, v_cat.source_department_id
                USING ERRCODE = '22023';
        END IF;
    END IF;

    v_final_priority := COALESCE(NULLIF(trim(p_priority), ''), v_g.priority);
    IF v_final_priority NOT IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW') THEN
        RAISE EXCEPTION 'Invalid priority: %', v_final_priority USING ERRCODE = '22023';
    END IF;

    -- Category master trigger enforces department_id, is_sensitive, identity_hiding, auto_resolution_allowed
    UPDATE app.grievances
    SET category_id = v_final_cat_id,
        jurisdiction_id = v_final_jur_id,
        priority = v_final_priority,
        version = version + 1,
        updated_at = now()
    WHERE id = v_g.id
    RETURNING * INTO v_updated;

    IF v_updated.category_id IS DISTINCT FROM v_g.category_id OR v_updated.department_id IS DISTINCT FROM v_g.department_id THEN
        INSERT INTO app.grievance_status_history (
            grievance_id, from_status, to_status, changed_by_user_id, actor_kind, reason_code, safe_note
        )
        VALUES (
            v_updated.id,
            v_g.status,
            v_updated.status,
            v_actor_id,
            CASE WHEN v_role IN ('supervisor', 'admin') THEN v_role ELSE 'officer' END,
            CASE WHEN p_action = 'confirm' THEN 'ROUTING_CONFIRMED' ELSE 'ROUTING_CORRECTED' END,
            left(trim(p_review_note), 300)
        );
    END IF;

    INSERT INTO app.policy_decisions (
        grievance_id, category_id, policy_version,
        sensitive, identity_hiding, auto_resolution_allowed,
        requires_human_review, decision_outcome, decided_by_kind, decided_by_user_id, reason_code
    )
    VALUES (
        v_updated.id,
        v_updated.category_id,
        'CATEGORY_MASTER_V1',
        v_updated.is_sensitive,
        v_updated.identity_hiding,
        v_updated.auto_resolution_allowed,
        false,
        CASE WHEN p_action = 'confirm' THEN 'STAFF_CONFIRMED_ROUTING' ELSE 'STAFF_CORRECTED_ROUTING' END,
        CASE WHEN v_role IN ('supervisor', 'admin') THEN v_role ELSE 'officer' END,
        v_actor_id,
        CASE WHEN p_action = 'confirm' THEN 'ROUTING_CONFIRMED' ELSE 'ROUTING_CORRECTED' END
    );

    SELECT * INTO v_latest_triage
    FROM app.grievance_triage_runs tr
    WHERE tr.grievance_id = v_updated.id
    ORDER BY tr.created_at DESC
    LIMIT 1;

    IF v_latest_triage.id IS NOT NULL THEN
        v_wf_run_id := v_latest_triage.workflow_run_id;
    ELSE
        INSERT INTO app.workflow_runs (
            grievance_id, workflow_name, status, correlation_id, started_at
        )
        VALUES (v_updated.id, 'grievance_manual_routing_review', 'RUNNING', v_corr_id, now())
        RETURNING id INTO v_wf_run_id;
    END IF;

    SELECT * INTO v_disp
    FROM app.dispatch_grievance_to_department_employee_in_tx(
        v_updated.id,
        v_latest_triage.id,
        v_updated.department_id,
        v_wf_run_id,
        v_corr_id,
        v_actor_id
    );

    IF v_latest_triage.id IS NOT NULL THEN
        UPDATE app.grievance_triage_runs
        SET human_review_status = CASE WHEN p_action = 'confirm' THEN 'CONFIRMED' ELSE 'CORRECTED' END,
            requires_human_review = (v_disp.dispatch_status <> 'DISPATCHED_TO_EMPLOYEE'),
            dispatch_status = v_disp.dispatch_status,
            target_department_agent_id = v_disp.target_agent_id,
            target_agent_revision_id = v_disp.target_revision_id,
            dispatched_work_item_id = v_disp.work_item_id,
            reviewed_by_user_id = v_actor_id,
            reviewed_at = now(),
            review_note = left(trim(p_review_note), 500)
        WHERE id = v_latest_triage.id;
    END IF;

    PERFORM app.append_audit_event(
        v_updated.id,
        CASE WHEN v_role IN ('supervisor', 'admin') THEN v_role ELSE 'officer' END,
        'grievance.routing_reviewed',
        'app.grievances',
        v_updated.id::text,
        'CATEGORY_MASTER_V1',
        'SUCCEEDED',
        jsonb_build_object(
            'action', p_action,
            'category_id', v_updated.category_id,
            'department_id', v_updated.department_id,
            'jurisdiction_id', v_updated.jurisdiction_id,
            'dispatch_status', COALESCE(v_disp.dispatch_status, 'NOT_ELIGIBLE')
        )
    );

    RETURN QUERY SELECT
        v_updated.id,
        v_updated.tracking_ref,
        v_updated.category_id,
        v_updated.department_id,
        v_updated.jurisdiction_id,
        v_updated.priority,
        v_updated.is_sensitive,
        v_updated.identity_hiding,
        v_updated.status,
        v_updated.version,
        COALESCE(v_disp.dispatch_status, 'NOT_ELIGIBLE'::text),
        v_disp.work_item_id;
END;
$$;

REVOKE ALL ON FUNCTION app.enqueue_grievance_classification_job(uuid, text) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.enqueue_grievance_classification_job(uuid, text) TO authenticated;
REVOKE ALL ON FUNCTION app.dispatch_grievance_to_department_employee_in_tx(uuid, uuid, uuid, uuid, uuid, uuid) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION app.record_grievance_triage_result(uuid, text, text, text, text, text, text, text, text, uuid, text, uuid, text, text, numeric, text, text, jsonb, jsonb, text, jsonb, boolean, jsonb, boolean, text, text) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.record_grievance_triage_result(uuid, text, text, text, text, text, text, text, text, uuid, text, uuid, text, text, numeric, text, text, jsonb, jsonb, text, jsonb, boolean, jsonb, boolean, text, text) TO authenticated;
REVOKE ALL ON FUNCTION app.apply_grievance_routing_review(text, text, text, uuid, text, text, integer) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.apply_grievance_routing_review(text, text, text, uuid, text, text, integer) TO authenticated;

CREATE OR REPLACE FUNCTION app.retry_grievance_employee_dispatch(
    p_ref_or_id text
)
RETURNS TABLE (
    grievance_id uuid,
    dispatch_status text,
    target_agent_id uuid,
    target_revision_id uuid,
    work_item_id uuid
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_g app.grievances%ROWTYPE;
    v_triage app.grievance_triage_runs%ROWTYPE;
    v_disp RECORD;
    v_corr_id uuid := gen_random_uuid();
    v_wf_run_id uuid;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required.' USING ERRCODE = '42501';
    END IF;

    BEGIN
        SELECT * INTO v_g FROM app.grievances g WHERE g.id = p_ref_or_id::uuid FOR UPDATE;
    EXCEPTION WHEN invalid_text_representation THEN
        SELECT * INTO v_g FROM app.grievances g WHERE upper(g.tracking_ref) = upper(trim(p_ref_or_id)) FOR UPDATE;
    END;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Grievance not found.' USING ERRCODE = 'P0002';
    END IF;

    IF NOT app.is_platform_admin(v_actor_id) AND NOT EXISTS (
        SELECT 1 FROM app.staff_assignments sa
        WHERE sa.user_id = v_actor_id
          AND sa.is_active = true
          AND sa.role IN ('officer', 'supervisor', 'admin')
          AND sa.department_id = v_g.department_id
          AND (sa.jurisdiction_id IS NULL OR v_g.jurisdiction_id IS NULL OR sa.jurisdiction_id = v_g.jurisdiction_id)
    ) THEN
        RAISE EXCEPTION 'Not authorized to retry dispatch for this grievance.' USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_triage
    FROM app.grievance_triage_runs tr
    WHERE tr.grievance_id = v_g.id
    ORDER BY tr.created_at DESC
    LIMIT 1;

    v_wf_run_id := v_triage.workflow_run_id;
    IF v_wf_run_id IS NULL THEN
        INSERT INTO app.workflow_runs (
            grievance_id, workflow_name, status, correlation_id, started_at
        )
        VALUES (v_g.id, 'grievance_dispatch_retry', 'RUNNING', v_corr_id, now())
        RETURNING id INTO v_wf_run_id;
    END IF;

    SELECT * INTO v_disp
    FROM app.dispatch_grievance_to_department_employee_in_tx(
        v_g.id,
        v_triage.id,
        v_g.department_id,
        v_wf_run_id,
        v_corr_id,
        v_actor_id
    );

    IF v_triage.id IS NOT NULL THEN
        UPDATE app.grievance_triage_runs
        SET dispatch_status = v_disp.dispatch_status,
            target_department_agent_id = v_disp.target_agent_id,
            target_agent_revision_id = v_disp.target_revision_id,
            dispatched_work_item_id = v_disp.work_item_id,
            requires_human_review = CASE
                WHEN v_disp.dispatch_status = 'DISPATCHED_TO_EMPLOYEE' AND NOT v_g.is_sensitive AND v_triage.validation_outcome = 'VALIDATED' THEN false
                ELSE v_triage.requires_human_review
            END
        WHERE id = v_triage.id;
    END IF;

    RETURN QUERY SELECT
        v_g.id,
        v_disp.dispatch_status,
        v_disp.target_agent_id,
        v_disp.target_revision_id,
        v_disp.work_item_id;
END;
$$;

REVOKE ALL ON FUNCTION app.retry_grievance_employee_dispatch(text) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.retry_grievance_employee_dispatch(text) TO authenticated;
