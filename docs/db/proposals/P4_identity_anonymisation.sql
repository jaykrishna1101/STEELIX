-- Proposal P4: Identity Anonymisation & Data Disclosure Audit
-- Tracks public-facing projections and pseudonymisation rules for citizen identity protection.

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

GRANT SELECT, INSERT ON app.data_disclosure_audit_logs TO authenticated;
ALTER TABLE app.data_disclosure_audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.data_disclosure_audit_logs FORCE ROW LEVEL SECURITY;

CREATE POLICY disclosure_audit_select ON app.data_disclosure_audit_logs
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = auth.uid()
              AND sa.is_active = true
        )
    );
