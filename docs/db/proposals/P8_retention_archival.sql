-- Proposal P8: Data Retention, Archival Policies & Legal Holds
-- DPDP and Maharashtra e-Governance record retention schedule and purge controls.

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

GRANT SELECT ON app.retention_policies TO authenticated;
GRANT SELECT, INSERT, UPDATE ON app.retention_holds TO authenticated;
GRANT SELECT, INSERT ON app.retention_execution_logs TO authenticated;

ALTER TABLE app.retention_policies ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.retention_holds ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.retention_execution_logs ENABLE ROW LEVEL SECURITY;

CREATE POLICY retention_policies_view ON app.retention_policies
    FOR SELECT TO authenticated USING (true);

CREATE POLICY retention_holds_staff ON app.retention_holds
    FOR ALL TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = auth.uid()
              AND sa.is_active = true
              AND sa.role IN ('supervisor', 'admin')
        )
    );
