-- Migration: Audit Immutability (P1), Consent (P3), Anonymisation Audit (P4), Access Hierarchy (P6), Retention (P8)

-- 1. P1 Immutable Audit-Event Foundation
CREATE OR REPLACE FUNCTION app.prevent_audit_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    RAISE EXCEPTION 'app.audit_events is immutable and append-only; % is prohibited.', TG_OP
        USING ERRCODE = '42501';
END;
$$;

REVOKE ALL ON FUNCTION app.prevent_audit_mutation() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.prevent_audit_mutation() FROM anon;
REVOKE ALL ON FUNCTION app.prevent_audit_mutation() FROM authenticated;

DROP TRIGGER IF EXISTS trg_audit_events_immutable ON app.audit_events;
CREATE TRIGGER trg_audit_events_immutable
    BEFORE UPDATE OR DELETE ON app.audit_events
    FOR EACH ROW
    EXECUTE FUNCTION app.prevent_audit_mutation();

CREATE OR REPLACE FUNCTION app.append_audit_event(
    p_grievance_id uuid,
    p_actor_kind text,
    p_action text,
    p_target_table text,
    p_target_id text,
    p_policy_version text DEFAULT NULL,
    p_outcome text DEFAULT 'SUCCEEDED',
    p_safe_metadata jsonb DEFAULT '{}'::jsonb
)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_event_id uuid;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required for audit events.'
            USING ERRCODE = '42501';
    END IF;

    IF p_actor_kind NOT IN ('citizen', 'officer', 'supervisor', 'agent', 'system') THEN
        RAISE EXCEPTION 'Invalid actor_kind: %', p_actor_kind
            USING ERRCODE = '22023';
    END IF;

    IF p_actor_kind = 'officer' AND NOT EXISTS (
        SELECT 1 FROM app.staff_assignments sa
        WHERE sa.user_id = v_actor_id AND sa.is_active = true AND sa.role IN ('officer', 'supervisor', 'admin')
    ) THEN
        RAISE EXCEPTION 'Caller is not authorized for officer audit attribution.'
            USING ERRCODE = '42501';
    END IF;

    IF p_actor_kind = 'supervisor' AND NOT EXISTS (
        SELECT 1 FROM app.staff_assignments sa
        WHERE sa.user_id = v_actor_id AND sa.is_active = true AND sa.role IN ('supervisor', 'admin')
    ) THEN
        RAISE EXCEPTION 'Caller is not authorized for supervisor audit attribution.'
            USING ERRCODE = '42501';
    END IF;

    IF p_grievance_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM app.grievances g
        WHERE g.id = p_grievance_id
          AND (
              g.citizen_user_id = v_actor_id
              OR g.assigned_officer_id = v_actor_id
              OR EXISTS (
                  SELECT 1 FROM app.staff_assignments sa
                  WHERE sa.user_id = v_actor_id
                    AND sa.is_active = true
                    AND sa.department_id = g.department_id
                    AND (sa.jurisdiction_id IS NULL OR sa.jurisdiction_id = g.jurisdiction_id)
              )
          )
    ) THEN
        RAISE EXCEPTION 'Target grievance is outside caller audit scope.'
            USING ERRCODE = '42501';
    END IF;

    INSERT INTO app.audit_events (
        grievance_id, actor_user_id, actor_kind, action,
        target_table, target_id, policy_version, outcome, safe_metadata
    )
    VALUES (
        p_grievance_id, v_actor_id, p_actor_kind, p_action,
        p_target_table, p_target_id, p_policy_version, p_outcome,
        COALESCE(p_safe_metadata, '{}'::jsonb)
    )
    RETURNING id INTO v_event_id;

    RETURN v_event_id;
END;
$$;

REVOKE ALL ON FUNCTION app.append_audit_event(uuid, text, text, text, text, text, text, jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.append_audit_event(uuid, text, text, text, text, text, text, jsonb) TO authenticated;

DROP POLICY IF EXISTS audit_events_self_actor_select ON app.audit_events;
CREATE POLICY audit_events_self_actor_select ON app.audit_events
    FOR SELECT TO authenticated
    USING (actor_user_id = app.current_actor_id());

-- 2. P3 Consent Records
CREATE TABLE IF NOT EXISTS app.consent_records (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_user_id uuid NOT NULL REFERENCES app.user_profiles(id) ON DELETE CASCADE,
    purpose text NOT NULL CHECK (
        purpose IN (
            'GRIEVANCE_SUBMISSION_ROUTING',
            'DEVICE_GPS_LOCATION',
            'EVIDENCE_ATTACHMENT_PROCESSING',
            'NOTIFICATION_UPDATES'
        )
    ),
    consent_version text NOT NULL CHECK (char_length(btrim(consent_version)) BETWEEN 1 AND 32),
    grievance_id uuid NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    status text NOT NULL DEFAULT 'GRANTED' CHECK (status IN ('GRANTED', 'REVOKED')),
    context_note text NULL CHECK (context_note IS NULL OR char_length(context_note) <= 300),
    granted_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz NULL,
    revocation_reason text NULL CHECK (revocation_reason IS NULL OR char_length(revocation_reason) <= 300),
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT chk_consent_revoked_timestamp CHECK (
        (status = 'GRANTED' AND revoked_at IS NULL)
        OR (status = 'REVOKED' AND revoked_at IS NOT NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_consent_records_actor_purpose
    ON app.consent_records (actor_user_id, purpose, granted_at DESC);

REVOKE ALL ON TABLE app.consent_records FROM PUBLIC;
REVOKE ALL ON TABLE app.consent_records FROM anon;
GRANT SELECT ON TABLE app.consent_records TO authenticated;
GRANT INSERT (actor_user_id, purpose, consent_version, grievance_id, status, context_note, granted_at) ON TABLE app.consent_records TO authenticated;
GRANT UPDATE (status, revoked_at, revocation_reason) ON TABLE app.consent_records TO authenticated;

ALTER TABLE app.consent_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.consent_records FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS consent_records_self_select ON app.consent_records;
CREATE POLICY consent_records_self_select ON app.consent_records
    FOR SELECT TO authenticated
    USING (actor_user_id = app.current_actor_id());

DROP POLICY IF EXISTS consent_records_self_insert ON app.consent_records;
CREATE POLICY consent_records_self_insert ON app.consent_records
    FOR INSERT TO authenticated
    WITH CHECK (
        actor_user_id = app.current_actor_id()
        AND status = 'GRANTED'
        AND revoked_at IS NULL
        AND (
            grievance_id IS NULL
            OR EXISTS (
                SELECT 1 FROM app.grievances g
                WHERE g.id = app.consent_records.grievance_id
                  AND g.citizen_user_id = app.current_actor_id()
            )
        )
    );

DROP POLICY IF EXISTS consent_records_self_revoke ON app.consent_records;
CREATE POLICY consent_records_self_revoke ON app.consent_records
    FOR UPDATE TO authenticated
    USING (actor_user_id = app.current_actor_id() AND status = 'GRANTED')
    WITH CHECK (
        actor_user_id = app.current_actor_id()
        AND status = 'REVOKED'
        AND revoked_at IS NOT NULL
    );

-- 3. P4 Data Disclosure Audit Logs
CREATE TABLE IF NOT EXISTS app.data_disclosure_audit_logs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    requested_by_user_id uuid NOT NULL REFERENCES app.user_profiles(id),
    audience text NOT NULL CHECK (audience IN ('PUBLIC', 'OFFICER_EXTERNAL', 'OPEN_DATA', 'TRANSPARENCY_REPORT')),
    fields_redacted text[] NOT NULL DEFAULT '{}',
    anonymisation_rule_applied text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_disclosure_audit_grievance
    ON app.data_disclosure_audit_logs (grievance_id);

REVOKE ALL ON TABLE app.data_disclosure_audit_logs FROM PUBLIC;
GRANT SELECT, INSERT ON TABLE app.data_disclosure_audit_logs TO authenticated;
ALTER TABLE app.data_disclosure_audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.data_disclosure_audit_logs FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS disclosure_audit_select ON app.data_disclosure_audit_logs;
CREATE POLICY disclosure_audit_select ON app.data_disclosure_audit_logs
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
        )
    );

DROP POLICY IF EXISTS disclosure_audit_insert ON app.data_disclosure_audit_logs;
CREATE POLICY disclosure_audit_insert ON app.data_disclosure_audit_logs
    FOR INSERT TO authenticated
    WITH CHECK (
        requested_by_user_id = app.current_actor_id()
        AND EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
        )
    );

-- 4. P6 Access Hierarchy & Staff Provisioning Audit
CREATE TABLE IF NOT EXISTS app.role_permissions (
    role text NOT NULL CHECK (role IN ('citizen', 'officer', 'supervisor', 'admin')),
    permission_code text NOT NULL,
    description text NOT NULL,
    PRIMARY KEY (role, permission_code)
);

CREATE TABLE IF NOT EXISTS app.staff_provisioning_audit (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    admin_user_id uuid NOT NULL REFERENCES app.user_profiles(id),
    target_user_id uuid NOT NULL REFERENCES app.user_profiles(id),
    assigned_role text NOT NULL CHECK (assigned_role IN ('officer', 'supervisor', 'admin')),
    department_id uuid NULL REFERENCES app.departments(id),
    action text NOT NULL CHECK (action IN ('ASSIGN', 'REVOKE', 'PROMOTE', 'DEMOTE')),
    reason text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_staff_provisioning_target
    ON app.staff_provisioning_audit (target_user_id);

REVOKE ALL ON TABLE app.role_permissions FROM PUBLIC;
REVOKE ALL ON TABLE app.staff_provisioning_audit FROM PUBLIC;
GRANT SELECT ON TABLE app.role_permissions TO authenticated;
GRANT SELECT, INSERT ON TABLE app.staff_provisioning_audit TO authenticated;

ALTER TABLE app.role_permissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.role_permissions FORCE ROW LEVEL SECURITY;
ALTER TABLE app.staff_provisioning_audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.staff_provisioning_audit FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS role_permissions_read ON app.role_permissions;
CREATE POLICY role_permissions_read ON app.role_permissions
    FOR SELECT TO authenticated USING (app.current_actor_id() IS NOT NULL);

DROP POLICY IF EXISTS staff_provisioning_admin ON app.staff_provisioning_audit;
CREATE POLICY staff_provisioning_admin ON app.staff_provisioning_audit
    FOR ALL TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role = 'admin'
        )
    )
    WITH CHECK (
        admin_user_id = app.current_actor_id()
        AND EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role = 'admin'
        )
    );

-- 5. P8 Retention Policies, Legal Holds & Execution Logs
CREATE TABLE IF NOT EXISTS app.retention_policies (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    data_category text NOT NULL UNIQUE CHECK (
        data_category IN ('GRIEVANCE_CASE_DATA', 'EVIDENCE_ATTACHMENTS', 'CITIZEN_PII_PRIVATE_DETAILS', 'AUDIT_LOGS')
    ),
    retention_days int NOT NULL CHECK (retention_days > 0),
    action_on_expiry text NOT NULL CHECK (action_on_expiry IN ('ARCHIVE', 'PURGE_PII', 'SOFT_DELETE', 'IMMUTABLE_PRESERVE')),
    is_active boolean NOT NULL DEFAULT true,
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.retention_holds (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    attachment_id uuid NULL REFERENCES app.grievance_attachments(id) ON DELETE CASCADE,
    hold_reason text NOT NULL CHECK (length(trim(hold_reason)) >= 5),
    placed_by_user_id uuid NOT NULL REFERENCES app.user_profiles(id),
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    released_at timestamptz NULL
);

CREATE TABLE IF NOT EXISTS app.retention_execution_logs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    data_category text NOT NULL,
    items_evaluated int NOT NULL DEFAULT 0,
    items_archived int NOT NULL DEFAULT 0,
    items_held int NOT NULL DEFAULT 0,
    execution_mode text NOT NULL CHECK (execution_mode IN ('SIMULATION', 'EXECUTION')),
    executed_by uuid NOT NULL REFERENCES app.user_profiles(id),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_retention_holds_grievance
    ON app.retention_holds (grievance_id);

REVOKE ALL ON TABLE app.retention_policies FROM PUBLIC;
REVOKE ALL ON TABLE app.retention_holds FROM PUBLIC;
REVOKE ALL ON TABLE app.retention_execution_logs FROM PUBLIC;
GRANT SELECT ON TABLE app.retention_policies TO authenticated;
GRANT SELECT, INSERT, UPDATE ON TABLE app.retention_holds TO authenticated;
GRANT SELECT, INSERT ON TABLE app.retention_execution_logs TO authenticated;

ALTER TABLE app.retention_policies ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.retention_policies FORCE ROW LEVEL SECURITY;
ALTER TABLE app.retention_holds ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.retention_holds FORCE ROW LEVEL SECURITY;
ALTER TABLE app.retention_execution_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.retention_execution_logs FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS retention_policies_view ON app.retention_policies;
CREATE POLICY retention_policies_view ON app.retention_policies
    FOR SELECT TO authenticated USING (app.current_actor_id() IS NOT NULL);

DROP POLICY IF EXISTS retention_holds_staff ON app.retention_holds;
CREATE POLICY retention_holds_staff ON app.retention_holds
    FOR ALL TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('supervisor', 'admin')
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('supervisor', 'admin')
        )
    );

DROP POLICY IF EXISTS retention_execution_logs_staff ON app.retention_execution_logs;
CREATE POLICY retention_execution_logs_staff ON app.retention_execution_logs
    FOR ALL TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('supervisor', 'admin')
        )
    )
    WITH CHECK (
        executed_by = app.current_actor_id()
        AND EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('supervisor', 'admin')
        )
    );
