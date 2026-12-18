-- Migration 0008: Performance indexes, default-deny privileges, and Row Level Security policies
-- Note: source_raw and app are NOT exposed through Supabase Data API (PostgREST).
-- FastAPI accesses app.* using the restricted hackfusion_app role with transaction-local
-- `SET LOCAL ROLE authenticated` + `set_config('request.jwt.claim.sub', ..., true)`.

-- =============================================================================
-- 1. Performance & Operational Indexes
-- =============================================================================
CREATE INDEX IF NOT EXISTS idx_raw_cat_batch ON source_raw.raw_category_master (batch_id);
CREATE INDEX IF NOT EXISTS idx_raw_dept_batch ON source_raw.raw_department_directory (batch_id);
CREATE INDEX IF NOT EXISTS idx_raw_hist_batch ON source_raw.raw_grievance_history (batch_id);

CREATE INDEX IF NOT EXISTS idx_category_master_dept ON app.category_master (responsible_department_id);
CREATE INDEX IF NOT EXISTS idx_hist_grievances_cat_dept ON app.historical_grievances (category_id, department_id);
CREATE INDEX IF NOT EXISTS idx_hist_grievances_juris ON app.historical_grievances (jurisdiction_id);
CREATE INDEX IF NOT EXISTS idx_hist_embeddings_lookup
    ON app.historical_embeddings (historical_grievance_id, model_name, model_version);

CREATE INDEX IF NOT EXISTS idx_staff_assignments_user_active
    ON app.staff_assignments (user_id, department_id, jurisdiction_id)
    WHERE is_active = true;

CREATE INDEX IF NOT EXISTS idx_grievances_citizen_created
    ON app.grievances (citizen_user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_grievances_queue_scope
    ON app.grievances (department_id, jurisdiction_id, status, priority);
CREATE INDEX IF NOT EXISTS idx_grievances_assigned_officer
    ON app.grievances (assigned_officer_id, status)
    WHERE assigned_officer_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_grievances_sla_due
    ON app.grievances (sla_due_at)
    WHERE status NOT IN ('RESOLVED', 'CLOSED');

CREATE INDEX IF NOT EXISTS idx_grievance_locations_point_gist
    ON app.grievance_locations USING GIST (exact_point)
    WHERE exact_point IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_grievance_attachments_grievance
    ON app.grievance_attachments (grievance_id)
    WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_grievance_status_hist_grievance
    ON app.grievance_status_history (grievance_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_incidents_dept_status
    ON app.incidents (department_id, status);
CREATE INDEX IF NOT EXISTS idx_incident_links_grievance
    ON app.incident_grievance_links (grievance_id, link_status);

CREATE INDEX IF NOT EXISTS idx_execution_events_stream
    ON app.execution_events (grievance_id, seq_id);
CREATE INDEX IF NOT EXISTS idx_workflow_jobs_claim
    ON app.workflow_jobs (status, next_retry_at, lease_until);
CREATE INDEX IF NOT EXISTS idx_outbox_events_pending
    ON app.outbox_events (delivery_status, created_at)
    WHERE delivery_status = 'PENDING';
CREATE INDEX IF NOT EXISTS idx_audit_events_grievance
    ON app.audit_events (grievance_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_notifications_recipient_inbox
    ON app.notifications (recipient_user_id, read_at, created_at DESC);

-- =============================================================================
-- 2. Auth Helper Function (transaction-local JWT claim lookup)
-- =============================================================================
CREATE OR REPLACE FUNCTION app.current_actor_id()
RETURNS uuid
LANGUAGE sql
STABLE
AS $$
    SELECT NULLIF(current_setting('request.jwt.claim.sub', true), '')::uuid;
$$;

-- =============================================================================
-- 3. Default-Deny Revokes & Least-Privilege Grants
-- =============================================================================
REVOKE ALL ON SCHEMA source_raw, app FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA source_raw FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA app FROM PUBLIC;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        EXECUTE 'REVOKE ALL ON SCHEMA source_raw, app FROM anon';
        EXECUTE 'REVOKE ALL ON ALL TABLES IN SCHEMA source_raw, app FROM anon';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        EXECUTE 'REVOKE ALL ON SCHEMA source_raw FROM authenticated';
        EXECUTE 'REVOKE ALL ON ALL TABLES IN SCHEMA source_raw FROM authenticated';
        EXECUTE 'GRANT USAGE ON SCHEMA app, extensions TO authenticated';
        EXECUTE 'REVOKE ALL ON ALL TABLES IN SCHEMA app FROM authenticated';
    END IF;
END
$$;

-- Authenticated reads on reference data (requires authenticated role + non-null actor claim via RLS)
GRANT SELECT ON
    app.departments,
    app.jurisdictions,
    app.department_jurisdictions,
    app.category_master,
    app.historical_grievances,
    app.historical_embeddings,
    app.department_sla_calendars,
    app.holiday_calendars
TO authenticated;

-- User profile & read-only own staff assignment view
GRANT SELECT ON app.user_profiles, app.staff_assignments TO authenticated;
GRANT INSERT (id, display_name, preferred_language) ON app.user_profiles TO authenticated;
GRANT UPDATE (display_name, preferred_language, updated_at) ON app.user_profiles TO authenticated;

-- Grievance domain tables (row & operation boundaries strictly enforced by RLS)
-- Citizens may only SELECT and INSERT own grievances; restricted column updates are for authorized staff workflows.
GRANT SELECT, INSERT ON app.grievances TO authenticated;
GRANT UPDATE (status, assigned_officer_id, resolved_at, closed_at, updated_at) ON app.grievances TO authenticated;
GRANT SELECT, INSERT ON app.grievance_private_details, app.grievance_locations TO authenticated;
GRANT SELECT, INSERT ON app.grievance_attachments TO authenticated;
GRANT SELECT, INSERT ON app.grievance_status_history, app.grievance_assignments TO authenticated;

-- Incidents & AI/Execution read projections
GRANT SELECT, INSERT, UPDATE ON app.incidents, app.incident_grievance_links TO authenticated;
GRANT SELECT ON app.ai_assessments, app.policy_decisions, app.workflow_runs, app.execution_events, app.audit_events TO authenticated;

-- In-app notifications: recipients read and mark read_at only
GRANT SELECT ON app.notifications TO authenticated;
GRANT UPDATE (read_at) ON app.notifications TO authenticated;

-- Note: app.workflow_jobs and app.outbox_events have ZERO grants to anon/authenticated;
-- only privileged worker/service paths interact with them.

-- =============================================================================
-- 4. Enable & Force Row Level Security on All Tables
-- =============================================================================
ALTER TABLE source_raw.import_batches ENABLE ROW LEVEL SECURITY;
ALTER TABLE source_raw.raw_department_directory ENABLE ROW LEVEL SECURITY;
ALTER TABLE source_raw.raw_category_master ENABLE ROW LEVEL SECURITY;
ALTER TABLE source_raw.raw_grievance_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE source_raw.import_batches FORCE ROW LEVEL SECURITY;
ALTER TABLE source_raw.raw_department_directory FORCE ROW LEVEL SECURITY;
ALTER TABLE source_raw.raw_category_master FORCE ROW LEVEL SECURITY;
ALTER TABLE source_raw.raw_grievance_history FORCE ROW LEVEL SECURITY;

ALTER TABLE app.departments ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.jurisdictions ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_jurisdictions ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.category_master ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.historical_grievances ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.historical_embeddings ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.user_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.staff_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.grievances ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_private_details ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_locations ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_attachments ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_status_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.incidents ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.incident_grievance_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_sla_calendars ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.holiday_calendars ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.ai_assessments ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.policy_decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.workflow_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.execution_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.workflow_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.outbox_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.notifications ENABLE ROW LEVEL SECURITY;

ALTER TABLE app.departments FORCE ROW LEVEL SECURITY;
ALTER TABLE app.jurisdictions FORCE ROW LEVEL SECURITY;
ALTER TABLE app.department_jurisdictions FORCE ROW LEVEL SECURITY;
ALTER TABLE app.category_master FORCE ROW LEVEL SECURITY;
ALTER TABLE app.historical_grievances FORCE ROW LEVEL SECURITY;
ALTER TABLE app.historical_embeddings FORCE ROW LEVEL SECURITY;
ALTER TABLE app.user_profiles FORCE ROW LEVEL SECURITY;
ALTER TABLE app.staff_assignments FORCE ROW LEVEL SECURITY;
ALTER TABLE app.grievances FORCE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_private_details FORCE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_locations FORCE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_attachments FORCE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_status_history FORCE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_assignments FORCE ROW LEVEL SECURITY;
ALTER TABLE app.incidents FORCE ROW LEVEL SECURITY;
ALTER TABLE app.incident_grievance_links FORCE ROW LEVEL SECURITY;
ALTER TABLE app.department_sla_calendars FORCE ROW LEVEL SECURITY;
ALTER TABLE app.holiday_calendars FORCE ROW LEVEL SECURITY;
ALTER TABLE app.ai_assessments FORCE ROW LEVEL SECURITY;
ALTER TABLE app.policy_decisions FORCE ROW LEVEL SECURITY;
ALTER TABLE app.workflow_runs FORCE ROW LEVEL SECURITY;
ALTER TABLE app.execution_events FORCE ROW LEVEL SECURITY;
ALTER TABLE app.workflow_jobs FORCE ROW LEVEL SECURITY;
ALTER TABLE app.outbox_events FORCE ROW LEVEL SECURITY;
ALTER TABLE app.audit_events FORCE ROW LEVEL SECURITY;
ALTER TABLE app.notifications FORCE ROW LEVEL SECURITY;

-- =============================================================================
-- 5. Policies: Reference Tables (Authenticated Non-Null Actor Only)
-- =============================================================================
CREATE POLICY ref_departments_select ON app.departments
    FOR SELECT TO authenticated USING (app.current_actor_id() IS NOT NULL);
CREATE POLICY ref_jurisdictions_select ON app.jurisdictions
    FOR SELECT TO authenticated USING (app.current_actor_id() IS NOT NULL);
CREATE POLICY ref_dept_juris_select ON app.department_jurisdictions
    FOR SELECT TO authenticated USING (app.current_actor_id() IS NOT NULL);
CREATE POLICY ref_category_master_select ON app.category_master
    FOR SELECT TO authenticated USING (app.current_actor_id() IS NOT NULL);
CREATE POLICY ref_hist_grievances_select ON app.historical_grievances
    FOR SELECT TO authenticated USING (app.current_actor_id() IS NOT NULL);
CREATE POLICY ref_hist_embeddings_select ON app.historical_embeddings
    FOR SELECT TO authenticated USING (app.current_actor_id() IS NOT NULL);
CREATE POLICY ref_sla_calendars_select ON app.department_sla_calendars
    FOR SELECT TO authenticated USING (app.current_actor_id() IS NOT NULL);
CREATE POLICY ref_holiday_calendars_select ON app.holiday_calendars
    FOR SELECT TO authenticated USING (app.current_actor_id() IS NOT NULL);

-- =============================================================================
-- 6. Policies: Profiles & Staff Assignments
-- =============================================================================
CREATE POLICY user_profiles_self_select ON app.user_profiles
    FOR SELECT TO authenticated
    USING (id = app.current_actor_id());

CREATE POLICY user_profiles_self_insert ON app.user_profiles
    FOR INSERT TO authenticated
    WITH CHECK (id = app.current_actor_id());

CREATE POLICY user_profiles_self_update ON app.user_profiles
    FOR UPDATE TO authenticated
    USING (id = app.current_actor_id())
    WITH CHECK (id = app.current_actor_id());

CREATE POLICY staff_assignments_self_select ON app.staff_assignments
    FOR SELECT TO authenticated
    USING (user_id = app.current_actor_id());

-- =============================================================================
-- 7. Policies: Grievances (Citizen Ownership, Officer Dept/Jurisdiction, Supervisor Scope, Fail-Closed NULL)
-- =============================================================================
CREATE POLICY grievances_citizen_select ON app.grievances
    FOR SELECT TO authenticated
    USING (citizen_user_id = app.current_actor_id());

CREATE POLICY grievances_citizen_insert ON app.grievances
    FOR INSERT TO authenticated
    WITH CHECK (
        citizen_user_id = app.current_actor_id()
        AND assigned_officer_id IS NULL
        AND status IN ('DRAFT', 'SUBMITTED')
        AND EXISTS (
            SELECT 1
            FROM app.category_master cm
            WHERE cm.category_id = app.grievances.category_id
              AND cm.responsible_department_id = app.grievances.department_id
              AND cm.default_priority = app.grievances.priority
              AND cm.sensitive = app.grievances.is_sensitive
              AND cm.identity_hiding = app.grievances.identity_hiding
              AND cm.auto_resolution_allowed = app.grievances.auto_resolution_allowed
        )
    );

-- Note: citizen-driven grievance updates/dispute/reopen are intentionally deferred to later milestones.

CREATE POLICY grievances_officer_select ON app.grievances
    FOR SELECT TO authenticated
    USING (
        app.grievances.department_id IS NOT NULL
        AND EXISTS (
            SELECT 1
            FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role = 'officer'
              AND sa.department_id IS NOT NULL
              AND sa.department_id = app.grievances.department_id
              AND (
                  app.grievances.assigned_officer_id = sa.user_id
                  OR (
                      app.grievances.is_sensitive = false
                      AND sa.jurisdiction_id IS NOT NULL
                      AND app.grievances.jurisdiction_id = sa.jurisdiction_id
                  )
              )
        )
    );

CREATE POLICY grievances_officer_update ON app.grievances
    FOR UPDATE TO authenticated
    USING (
        app.grievances.department_id IS NOT NULL
        AND EXISTS (
            SELECT 1
            FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role = 'officer'
              AND sa.department_id = app.grievances.department_id
              AND (
                  app.grievances.assigned_officer_id = sa.user_id
                  OR (
                      app.grievances.is_sensitive = false
                      AND sa.jurisdiction_id IS NOT NULL
                      AND app.grievances.jurisdiction_id = sa.jurisdiction_id
                  )
              )
        )
    )
    WITH CHECK (
        app.grievances.department_id IS NOT NULL
        AND EXISTS (
            SELECT 1
            FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role = 'officer'
              AND sa.department_id = app.grievances.department_id
        )
    );

-- Supervisors see non-sensitive grievances within their department & optional jurisdiction scope.
CREATE POLICY grievances_supervisor_select ON app.grievances
    FOR SELECT TO authenticated
    USING (
        app.grievances.department_id IS NOT NULL
        AND app.grievances.is_sensitive = false
        AND EXISTS (
            SELECT 1
            FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role = 'supervisor'
              AND sa.department_id IS NOT NULL
              AND sa.department_id = app.grievances.department_id
              AND (
                  sa.jurisdiction_id IS NULL
                  OR app.grievances.jurisdiction_id = sa.jurisdiction_id
              )
        )
    );

-- =============================================================================
-- 8. Policies: Restricted Details, Exact GPS & Attachments
-- =============================================================================
-- Strictly scoped to grievance owner or explicitly assigned officer; never exposed in broad scans.
CREATE POLICY private_details_select ON app.grievance_private_details
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_private_details.grievance_id
              AND (
                  g.citizen_user_id = app.current_actor_id()
                  OR g.assigned_officer_id = app.current_actor_id()
              )
        )
    );

CREATE POLICY private_details_citizen_insert ON app.grievance_private_details
    FOR INSERT TO authenticated
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_private_details.grievance_id
              AND g.citizen_user_id = app.current_actor_id()
        )
    );

CREATE POLICY grievance_locations_select ON app.grievance_locations
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_locations.grievance_id
              AND (
                  g.citizen_user_id = app.current_actor_id()
                  OR g.assigned_officer_id = app.current_actor_id()
              )
        )
    );

CREATE POLICY grievance_locations_citizen_insert ON app.grievance_locations
    FOR INSERT TO authenticated
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_locations.grievance_id
              AND g.citizen_user_id = app.current_actor_id()
        )
    );

CREATE POLICY grievance_attachments_select ON app.grievance_attachments
    FOR SELECT TO authenticated
    USING (
        deleted_at IS NULL
        AND EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_attachments.grievance_id
              AND (
                  g.citizen_user_id = app.current_actor_id()
                  OR g.assigned_officer_id = app.current_actor_id()
              )
        )
    );

CREATE POLICY grievance_attachments_insert ON app.grievance_attachments
    FOR INSERT TO authenticated
    WITH CHECK (
        uploaded_by = app.current_actor_id()
        AND EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_attachments.grievance_id
              AND (
                  g.citizen_user_id = app.current_actor_id()
                  OR g.assigned_officer_id = app.current_actor_id()
              )
        )
    );

CREATE POLICY grievance_history_select ON app.grievance_status_history
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_status_history.grievance_id
        )
    );

CREATE POLICY grievance_history_insert ON app.grievance_status_history
    FOR INSERT TO authenticated
    WITH CHECK (
        changed_by_user_id = app.current_actor_id()
        AND (
            (
                actor_kind = 'citizen'
                AND from_status IS NULL
                AND to_status IN ('DRAFT', 'SUBMITTED')
                AND EXISTS (
                    SELECT 1 FROM app.grievances g
                    WHERE g.id = app.grievance_status_history.grievance_id
                      AND g.citizen_user_id = app.current_actor_id()
                )
            )
            OR (
                actor_kind IN ('officer', 'supervisor')
                AND EXISTS (
                    SELECT 1
                    FROM app.grievances g
                    JOIN app.staff_assignments sa
                      ON sa.department_id = g.department_id
                     AND sa.user_id = app.current_actor_id()
                     AND sa.is_active = true
                     AND sa.role = app.grievance_status_history.actor_kind
                    WHERE g.id = app.grievance_status_history.grievance_id
                )
            )
        )
    );

CREATE POLICY grievance_assignments_select ON app.grievance_assignments
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_assignments.grievance_id
        )
    );

CREATE POLICY grievance_assignments_staff_insert ON app.grievance_assignments
    FOR INSERT TO authenticated
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.department_id = app.grievance_assignments.department_id
        )
    );

-- =============================================================================
-- 9. Policies: Incidents, AI/Policy/Execution/Audit Projections & Notifications
-- =============================================================================
CREATE POLICY incidents_staff_select ON app.incidents
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.department_id = app.incidents.department_id
              AND (sa.jurisdiction_id IS NULL OR app.incidents.jurisdiction_id = sa.jurisdiction_id)
        )
    );

CREATE POLICY incidents_staff_insert ON app.incidents
    FOR INSERT TO authenticated
    WITH CHECK (
        created_by_user_id = app.current_actor_id()
        AND EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.department_id = app.incidents.department_id
        )
    );

CREATE POLICY incidents_staff_update ON app.incidents
    FOR UPDATE TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.department_id = app.incidents.department_id
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.department_id = app.incidents.department_id
        )
    );

CREATE POLICY incident_links_staff_select ON app.incident_grievance_links
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.incident_grievance_links.grievance_id
        )
    );

CREATE POLICY incident_links_staff_write ON app.incident_grievance_links
    FOR INSERT TO authenticated
    WITH CHECK (
        EXISTS (
            SELECT 1
            FROM app.incidents i
            JOIN app.staff_assignments sa
              ON sa.department_id = i.department_id
             AND sa.user_id = app.current_actor_id()
             AND sa.is_active = true
            WHERE i.id = app.incident_grievance_links.incident_id
        )
    );

CREATE POLICY incident_links_staff_update ON app.incident_grievance_links
    FOR UPDATE TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM app.incidents i
            JOIN app.staff_assignments sa
              ON sa.department_id = i.department_id
             AND sa.user_id = app.current_actor_id()
             AND sa.is_active = true
            WHERE i.id = app.incident_grievance_links.incident_id
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1
            FROM app.incidents i
            JOIN app.staff_assignments sa
              ON sa.department_id = i.department_id
             AND sa.user_id = app.current_actor_id()
             AND sa.is_active = true
            WHERE i.id = app.incident_grievance_links.incident_id
        )
    );

CREATE POLICY ai_assessments_scoped_select ON app.ai_assessments
    FOR SELECT TO authenticated
    USING (
        EXISTS (SELECT 1 FROM app.grievances g WHERE g.id = app.ai_assessments.grievance_id)
    );

CREATE POLICY policy_decisions_scoped_select ON app.policy_decisions
    FOR SELECT TO authenticated
    USING (
        EXISTS (SELECT 1 FROM app.grievances g WHERE g.id = app.policy_decisions.grievance_id)
    );

CREATE POLICY workflow_runs_scoped_select ON app.workflow_runs
    FOR SELECT TO authenticated
    USING (
        grievance_id IS NOT NULL
        AND EXISTS (SELECT 1 FROM app.grievances g WHERE g.id = app.workflow_runs.grievance_id)
    );

CREATE POLICY execution_events_scoped_select ON app.execution_events
    FOR SELECT TO authenticated
    USING (
        grievance_id IS NOT NULL
        AND EXISTS (SELECT 1 FROM app.grievances g WHERE g.id = app.execution_events.grievance_id)
    );

CREATE POLICY audit_events_scoped_select ON app.audit_events
    FOR SELECT TO authenticated
    USING (
        grievance_id IS NOT NULL
        AND EXISTS (SELECT 1 FROM app.grievances g WHERE g.id = app.audit_events.grievance_id)
    );

-- In-app notifications: strictly recipient-scoped, never cross-user
CREATE POLICY notifications_recipient_select ON app.notifications
    FOR SELECT TO authenticated
    USING (recipient_user_id = app.current_actor_id());

CREATE POLICY notifications_recipient_mark_read ON app.notifications
    FOR UPDATE TO authenticated
    USING (recipient_user_id = app.current_actor_id())
    WITH CHECK (recipient_user_id = app.current_actor_id());
