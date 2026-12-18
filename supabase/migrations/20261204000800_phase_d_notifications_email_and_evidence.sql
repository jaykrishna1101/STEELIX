-- Phase D: Notifications Outbox Worker Grants, Evidence Upload/Redaction Provenance,
-- Department Email Intake/Sync Losslessness & Reconcile Attempt Tracking.

-- =============================================================================
-- 1. Notification Outbox & Evidence Derivative/Redaction Worker Role Grants
-- =============================================================================
DO $$
DECLARE
    tbl text;
    phase_d_tables text[] := ARRAY[
        'app.notification_outbox',
        'app.notification_suppressions',
        'app.grievance_attachment_derivatives',
        'app.evidence_redaction_events',
        'app.category_master'
    ];
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'loksuno_service_worker') THEN
        FOREACH tbl IN ARRAY phase_d_tables LOOP
            IF to_regclass(tbl) IS NOT NULL THEN
                EXECUTE format(
                    'GRANT SELECT, INSERT, UPDATE ON TABLE %s TO loksuno_service_worker',
                    tbl
                );
                EXECUTE format('DROP POLICY IF EXISTS backend_worker_scoped_access ON %s', tbl);
                EXECUTE format(
                    'CREATE POLICY backend_worker_scoped_access ON %s FOR ALL TO loksuno_service_worker '
                    'USING (current_setting(''app.execution_context'', true) = ''backend_worker'') '
                    'WITH CHECK (current_setting(''app.execution_context'', true) = ''backend_worker'')',
                    tbl
                );
            END IF;
        END LOOP;
    END IF;
END
$$;

-- =============================================================================
-- 2. Evidence Redaction Source Hash Binding
-- =============================================================================
ALTER TABLE app.evidence_redaction_events
    ADD COLUMN IF NOT EXISTS source_sha256 text NULL
    CHECK (source_sha256 IS NULL OR source_sha256 ~ '^[0-9a-f]{64}$');

-- =============================================================================
-- 3. Email Intake Attachments FAILED_UPLOAD Status & Sync Batch Checkpoints
-- =============================================================================
DO $$
DECLARE
    v_con text;
BEGIN
    SELECT conname INTO v_con
    FROM pg_constraint
    WHERE conrelid = 'app.department_email_intake_attachments'::regclass
      AND contype = 'c'
      AND pg_get_constraintdef(oid) LIKE '%validation_status%'
    LIMIT 1;
    IF v_con IS NOT NULL THEN
        EXECUTE format(
            'ALTER TABLE app.department_email_intake_attachments DROP CONSTRAINT %I',
            v_con
        );
    END IF;
END
$$;

ALTER TABLE app.department_email_intake_attachments
    ADD CONSTRAINT department_email_intake_attachments_validation_status_check
    CHECK (validation_status IN ('VALIDATED', 'REJECTED', 'FAILED_FETCH', 'FAILED_UPLOAD'));

ALTER TABLE app.department_email_intake_attachments
    ADD COLUMN IF NOT EXISTS storage_bucket text NULL;

-- =============================================================================
-- 4. Declared Unclassified Fallback Category Hook & Outbound Reconcile Attempts
-- =============================================================================
ALTER TABLE app.departments
    ADD COLUMN IF NOT EXISTS default_intake_category_id text NULL
    REFERENCES app.category_master(category_id) ON DELETE SET NULL;

ALTER TABLE app.department_email_outbound
    ADD COLUMN IF NOT EXISTS reconcile_attempt_count int NOT NULL DEFAULT 0 CHECK (reconcile_attempt_count >= 0),
    ADD COLUMN IF NOT EXISTS last_reconcile_at timestamptz NULL;
