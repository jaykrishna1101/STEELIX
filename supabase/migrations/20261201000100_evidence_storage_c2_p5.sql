-- Migration: Evidence Storage Security (C1), Safe Derivatives (C2), and Evidence Redaction (P5)
-- Depends on: 20261129000100_c1_evidence_attachments.sql (app.storage_citizen_owns_grievance)

-- 1. Enforce private bucket settings & approved MIME types on Greviance_uploads
UPDATE storage.buckets
SET public = false,
    file_size_limit = 10485760,
    allowed_mime_types = ARRAY['image/jpeg', 'image/png', 'image/webp', 'application/pdf']
WHERE id = 'Greviance_uploads';

-- 2. Storage RLS Policies for Private Bucket `Greviance_uploads`
DROP POLICY IF EXISTS c1_evidence_owner_insert ON storage.objects;
CREATE POLICY c1_evidence_owner_insert
ON storage.objects
FOR INSERT
TO authenticated
WITH CHECK (
    bucket_id = 'Greviance_uploads'
    AND (storage.foldername(name))[1] = auth.uid()::text
    AND array_length(storage.foldername(name), 1) = 2
    AND name ~ '^[0-9a-f-]+/[0-9a-f-]+/[0-9a-f-]+\.(jpg|png|webp|pdf)$'
    AND app.storage_citizen_owns_grievance((storage.foldername(name))[2])
);

DROP POLICY IF EXISTS c1_evidence_owner_or_assigned_select ON storage.objects;
DROP POLICY IF EXISTS c1_evidence_owner_select ON storage.objects;
CREATE POLICY c1_evidence_owner_select
ON storage.objects
FOR SELECT
TO authenticated
USING (
    bucket_id = 'Greviance_uploads'
    AND (storage.foldername(name))[1] = auth.uid()::text
    AND array_length(storage.foldername(name), 1) = 2
    AND name ~ '^[0-9a-f-]+/[0-9a-f-]+/[0-9a-f-]+\.(jpg|png|webp|pdf)$'
    AND app.storage_citizen_owns_grievance((storage.foldername(name))[2])
);

DROP POLICY IF EXISTS c1_evidence_owner_delete ON storage.objects;
CREATE POLICY c1_evidence_owner_delete
ON storage.objects
FOR DELETE
TO authenticated
USING (
    bucket_id = 'Greviance_uploads'
    AND (storage.foldername(name))[1] = auth.uid()::text
    AND array_length(storage.foldername(name), 1) = 2
    AND name ~ '^[0-9a-f-]+/[0-9a-f-]+/[0-9a-f-]+\.(jpg|png|webp|pdf)$'
    AND app.storage_citizen_owns_grievance((storage.foldername(name))[2])
);

-- 3. C2 Safe Image Derivatives Table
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

REVOKE ALL ON TABLE app.grievance_attachment_derivatives FROM PUBLIC;
GRANT SELECT, INSERT ON TABLE app.grievance_attachment_derivatives TO authenticated;
ALTER TABLE app.grievance_attachment_derivatives ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_attachment_derivatives FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS attachment_derivatives_select ON app.grievance_attachment_derivatives;
CREATE POLICY attachment_derivatives_select ON app.grievance_attachment_derivatives
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.grievance_attachments a
            JOIN app.grievances g ON g.id = a.grievance_id
            WHERE a.id = app.grievance_attachment_derivatives.attachment_id
              AND (
                  g.citizen_user_id = app.current_actor_id()
                  OR EXISTS (
                      SELECT 1 FROM app.staff_assignments sa
                      WHERE sa.user_id = app.current_actor_id()
                        AND sa.is_active = true
                        AND sa.department_id = g.department_id
                  )
              )
        )
    );

DROP POLICY IF EXISTS attachment_derivatives_insert ON app.grievance_attachment_derivatives;
CREATE POLICY attachment_derivatives_insert ON app.grievance_attachment_derivatives
    FOR INSERT TO authenticated
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM app.grievance_attachments a
            JOIN app.grievances g ON g.id = a.grievance_id
            WHERE a.id = app.grievance_attachment_derivatives.attachment_id
              AND (
                  g.citizen_user_id = app.current_actor_id()
                  OR EXISTS (
                      SELECT 1 FROM app.staff_assignments sa
                      WHERE sa.user_id = app.current_actor_id()
                        AND sa.is_active = true
                        AND sa.department_id = g.department_id
                  )
              )
        )
    );

-- 4. P5 Evidence Redaction Audit Trail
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

REVOKE ALL ON TABLE app.evidence_redaction_events FROM PUBLIC;
GRANT SELECT, INSERT ON TABLE app.evidence_redaction_events TO authenticated;
ALTER TABLE app.evidence_redaction_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.evidence_redaction_events FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS evidence_redaction_select ON app.evidence_redaction_events;
CREATE POLICY evidence_redaction_select ON app.evidence_redaction_events
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.grievance_attachments a
            JOIN app.grievances g ON g.id = a.grievance_id
            WHERE a.id = app.evidence_redaction_events.attachment_id
              AND (
                  g.citizen_user_id = app.current_actor_id()
                  OR EXISTS (
                      SELECT 1 FROM app.staff_assignments sa
                      WHERE sa.user_id = app.current_actor_id()
                        AND sa.is_active = true
                        AND sa.department_id = g.department_id
                  )
              )
        )
    );

DROP POLICY IF EXISTS evidence_redaction_insert ON app.evidence_redaction_events;
CREATE POLICY evidence_redaction_insert ON app.evidence_redaction_events
    FOR INSERT TO authenticated
    WITH CHECK (
        redacted_by_user_id = app.current_actor_id()
        AND EXISTS (
            SELECT 1 FROM app.grievance_attachments a
            JOIN app.grievances g ON g.id = a.grievance_id
            JOIN app.staff_assignments sa
              ON sa.user_id = app.current_actor_id()
             AND sa.is_active = true
             AND sa.department_id = g.department_id
            WHERE a.id = app.evidence_redaction_events.attachment_id
        )
    );
