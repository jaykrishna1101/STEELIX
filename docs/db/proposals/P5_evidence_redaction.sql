-- Proposal P5: Evidence Redaction Workflow & Audit Trail
-- Tracks irreversible redaction operations applied to evidence images while keeping originals immutable.

CREATE TABLE IF NOT EXISTS app.evidence_redaction_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    attachment_id uuid NOT NULL REFERENCES app.grievance_attachments(id) ON DELETE CASCADE,
    redacted_by_user_id uuid NOT NULL REFERENCES app.user_profiles(id),
    reason text NOT NULL CHECK (length(trim(reason)) >= 3),
    redaction_style text NOT NULL DEFAULT 'SOLID_BLACK' CHECK (redaction_style IN ('SOLID_BLACK', 'BLUR', 'PIXELATE')),
    bounding_boxes jsonb NOT NULL DEFAULT '[]'::jsonb,
    redacted_storage_object_key text NOT NULL UNIQUE,
    redacted_sha256 text NOT NULL CHECK (redacted_sha256 ~ '^[0-9a-f]{64}$'),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_evidence_redactions_attachment
    ON app.evidence_redaction_events (attachment_id);

GRANT SELECT, INSERT ON app.evidence_redaction_events TO authenticated;
ALTER TABLE app.evidence_redaction_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.evidence_redaction_events FORCE ROW LEVEL SECURITY;

CREATE POLICY evidence_redaction_select ON app.evidence_redaction_events
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.grievance_attachments a
            JOIN app.grievances g ON g.id = a.grievance_id
            WHERE a.id = app.evidence_redaction_events.attachment_id
              AND (
                  g.citizen_user_id = auth.uid()
                  OR EXISTS (
                      SELECT 1 FROM app.staff_assignments sa
                      WHERE sa.user_id = auth.uid()
                        AND sa.is_active = true
                        AND sa.department_id = g.department_id
                  )
              )
        )
    );
