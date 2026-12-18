-- Proposal C2: Server-side Image Validation, EXIF Stripping, Orientation Normalisation & Safe Derivatives
-- Tracks derived media assets (thumbnails, web-optimized previews, redacted derivatives)

CREATE TABLE IF NOT EXISTS app.grievance_attachment_derivatives (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    attachment_id uuid NOT NULL REFERENCES app.grievance_attachments(id) ON DELETE CASCADE,
    derivative_type text NOT NULL CHECK (derivative_type IN ('THUMBNAIL', 'PREVIEW', 'CLEAN_FULL', 'REDACTED')),
    storage_bucket text NOT NULL,
    storage_object_key text NOT NULL UNIQUE,
    mime_type text NOT NULL,
    width int NOT NULL CHECK (width > 0),
    height int NOT NULL CHECK (height > 0),
    file_size_bytes bigint NOT NULL CHECK (file_size_bytes > 0),
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    exif_stripped boolean NOT NULL DEFAULT true,
    orientation_corrected boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_attachment_derivatives_attachment
    ON app.grievance_attachment_derivatives (attachment_id);

GRANT SELECT, INSERT ON app.grievance_attachment_derivatives TO authenticated;
ALTER TABLE app.grievance_attachment_derivatives ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_attachment_derivatives FORCE ROW LEVEL SECURITY;

CREATE POLICY attachment_derivatives_select ON app.grievance_attachment_derivatives
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.grievance_attachments a
            JOIN app.grievances g ON g.id = a.grievance_id
            WHERE a.id = app.grievance_attachment_derivatives.attachment_id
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
