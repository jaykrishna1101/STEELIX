-- Migration: Phase 4R Resolution Attempts, Resolution Evidence & Dispute Counter-Evidence
-- UNAPPLIED LOCAL MIGRATION — requires owner review before applying to hosted Supabase.
-- Preserves existing app.grievance_attachments and 'Greviance_uploads' complaint rules untouched.

-- =============================================================================
-- 1. Resolution Attempts (Tracks immutable multi-attempt history across reopens)
-- =============================================================================
CREATE TABLE IF NOT EXISTS app.grievance_resolution_attempts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    attempt_number integer NOT NULL CHECK (attempt_number >= 1),
    submitted_by_user_id uuid NOT NULL REFERENCES app.user_profiles(id),
    resolution_note text NOT NULL DEFAULT '',
    target_status text NULL CHECK (
        target_status IS NULL OR target_status IN ('RESOLUTION_PENDING_REVIEW', 'RESOLVED')
    ),
    status_history_id uuid NULL REFERENCES app.grievance_status_history(id) ON DELETE SET NULL,
    review_outcome text NOT NULL DEFAULT 'PENDING' CHECK (
        review_outcome IN (
            'PENDING',
            'SUBMITTED',
            'APPROVED',
            'RETURNED',
            'CLOSED',
            'DISPUTED',
            'REOPENED',
            'SUPERSEDED',
            'ABANDONED'
        )
    ),
    is_citizen_visible boolean NOT NULL DEFAULT false,
    reviewed_by_user_id uuid NULL REFERENCES app.user_profiles(id),
    review_note text NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    finalized_at timestamptz NULL,
    reviewed_at timestamptz NULL,
    CONSTRAINT uq_grievance_resolution_attempt_number UNIQUE (grievance_id, attempt_number)
);

CREATE INDEX IF NOT EXISTS idx_resolution_attempts_grievance_created
    ON app.grievance_resolution_attempts (grievance_id, attempt_number DESC, created_at DESC);

-- =============================================================================
-- 2. Link Citizen Disputes to Resolution Attempt Being Disputed
-- =============================================================================
ALTER TABLE app.grievance_disputes
    ADD COLUMN IF NOT EXISTS resolution_attempt_id uuid NULL
    REFERENCES app.grievance_resolution_attempts(id) ON DELETE SET NULL;

-- =============================================================================
-- 3. Dedicated Lifecycle Evidence Table (Resolution & Dispute Evidence)
-- =============================================================================
-- Separate from complaint app.grievance_attachments so complaint MIME/size limits
-- stay untouched while resolution/dispute uploads enforce staging, purpose, and
-- attempt/dispute attribution guarantees.
CREATE TABLE IF NOT EXISTS app.grievance_lifecycle_evidence (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    evidence_purpose text NOT NULL CHECK (
        evidence_purpose IN ('RESOLUTION_EVIDENCE', 'DISPUTE_EVIDENCE')
    ),
    resolution_attempt_id uuid NULL REFERENCES app.grievance_resolution_attempts(id) ON DELETE RESTRICT,
    dispute_id uuid NULL REFERENCES app.grievance_disputes(id) ON DELETE RESTRICT,
    uploaded_by uuid NOT NULL REFERENCES app.user_profiles(id),
    actor_role text NOT NULL CHECK (actor_role IN ('officer', 'supervisor', 'admin', 'citizen')),
    storage_bucket text NOT NULL,
    storage_object_key text NOT NULL UNIQUE,
    original_filename text NOT NULL,
    declared_mime_type text NOT NULL,
    verified_mime_type text NOT NULL CHECK (
        verified_mime_type IN (
            'image/jpeg',
            'image/png',
            'image/webp',
            'application/pdf',
            'video/mp4',
            'video/webm'
        )
    ),
    media_kind text NOT NULL CHECK (media_kind IN ('image', 'document', 'video')),
    file_size_bytes bigint NOT NULL CHECK (file_size_bytes > 0 AND file_size_bytes <= 26214400),
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    exif_stripped boolean NOT NULL DEFAULT false,
    metadata_sanitized boolean NOT NULL DEFAULT false,
    image_width integer NULL CHECK (image_width IS NULL OR image_width > 0),
    image_height integer NULL CHECK (image_height IS NULL OR image_height > 0),
    video_duration_seconds numeric(6,2) NULL CHECK (
        video_duration_seconds IS NULL OR (video_duration_seconds > 0 AND video_duration_seconds <= 60)
    ),
    visibility text NOT NULL CHECK (
        visibility IN (
            'STAFF_ONLY_STAGED',
            'STAFF_REVIEW_ONLY',
            'CITIZEN_OWNER_STAGED',
            'CASE_PARTICIPANTS'
        )
    ),
    upload_state text NOT NULL DEFAULT 'STAGED' CHECK (
        upload_state IN ('STAGED', 'FINALIZED', 'ABANDONED', 'CLEANED_UP')
    ),
    staging_expires_at timestamptz NULL,
    legal_hold_protected boolean NOT NULL DEFAULT false,
    deleted_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    finalized_at timestamptz NULL,
    CONSTRAINT chk_lifecycle_purpose_constraints CHECK (
        (evidence_purpose = 'RESOLUTION_EVIDENCE' AND resolution_attempt_id IS NOT NULL)
        OR (
            evidence_purpose = 'DISPUTE_EVIDENCE'
            AND (upload_state <> 'FINALIZED' OR dispute_id IS NOT NULL)
        )
    ),
    CONSTRAINT chk_lifecycle_media_size_bounds CHECK (
        (media_kind IN ('image', 'document') AND file_size_bytes <= 10485760)
        OR (media_kind = 'video' AND file_size_bytes <= 26214400)
    )
);

CREATE INDEX IF NOT EXISTS idx_lifecycle_evidence_grievance_active
    ON app.grievance_lifecycle_evidence (grievance_id, evidence_purpose, created_at DESC)
    WHERE deleted_at IS NULL AND upload_state IN ('STAGED', 'FINALIZED');

CREATE INDEX IF NOT EXISTS idx_lifecycle_evidence_staged_cleanup
    ON app.grievance_lifecycle_evidence (staging_expires_at)
    WHERE upload_state = 'STAGED' AND deleted_at IS NULL;

-- =============================================================================
-- 4. Immutability Guard on Finalized Lifecycle Evidence
-- =============================================================================
CREATE OR REPLACE FUNCTION app.enforce_lifecycle_evidence_immutability()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    IF old.upload_state = 'FINALIZED' THEN
        IF new.grievance_id IS DISTINCT FROM old.grievance_id
           OR new.evidence_purpose IS DISTINCT FROM old.evidence_purpose
           OR new.resolution_attempt_id IS DISTINCT FROM old.resolution_attempt_id
           OR new.dispute_id IS DISTINCT FROM old.dispute_id
           OR new.uploaded_by IS DISTINCT FROM old.uploaded_by
           OR new.storage_object_key IS DISTINCT FROM old.storage_object_key
           OR new.sha256 IS DISTINCT FROM old.sha256
           OR new.file_size_bytes IS DISTINCT FROM old.file_size_bytes
           OR new.upload_state <> 'FINALIZED'
        THEN
            RAISE EXCEPTION 'Finalized lifecycle evidence metadata is immutable.';
        END IF;

        IF old.visibility = 'CASE_PARTICIPANTS' AND new.visibility <> 'CASE_PARTICIPANTS' THEN
            RAISE EXCEPTION 'Citizen-visible finalized evidence cannot be hidden retroactively.';
        END IF;
    END IF;
    RETURN new;
END;
$$;

DROP TRIGGER IF EXISTS trg_lifecycle_evidence_immutability ON app.grievance_lifecycle_evidence;
CREATE TRIGGER trg_lifecycle_evidence_immutability
    BEFORE UPDATE ON app.grievance_lifecycle_evidence
    FOR EACH ROW
    EXECUTE FUNCTION app.enforce_lifecycle_evidence_immutability();

-- =============================================================================
-- 5. Least-Privilege Grants & Row-Level Security
-- =============================================================================
REVOKE ALL ON TABLE app.grievance_resolution_attempts FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE app.grievance_lifecycle_evidence FROM PUBLIC, anon, authenticated;

GRANT SELECT, INSERT, UPDATE ON TABLE app.grievance_resolution_attempts TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE app.grievance_lifecycle_evidence TO authenticated;

ALTER TABLE app.grievance_resolution_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_resolution_attempts FORCE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_lifecycle_evidence ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_lifecycle_evidence FORCE ROW LEVEL SECURITY;

-- Citizens see only approved/citizen-visible attempts; scoped staff see department attempts
-- (sensitive cases restricted to assigned officer or admin).
DROP POLICY IF EXISTS resolution_attempts_select ON app.grievance_resolution_attempts;
CREATE POLICY resolution_attempts_select ON app.grievance_resolution_attempts
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_resolution_attempts.grievance_id
              AND (
                  (
                      g.citizen_user_id = app.current_actor_id()
                      AND app.grievance_resolution_attempts.is_citizen_visible = true
                  )
                  OR EXISTS (
                      SELECT 1 FROM app.staff_assignments sa
                      WHERE sa.user_id = app.current_actor_id()
                        AND sa.is_active = true
                        AND (
                            sa.role = 'admin'
                            OR (
                                g.department_id IS NOT NULL
                                AND sa.department_id = g.department_id
                                AND (sa.jurisdiction_id IS NULL OR g.jurisdiction_id = sa.jurisdiction_id)
                                AND (g.is_sensitive = false OR g.assigned_officer_id = app.current_actor_id())
                            )
                        )
                  )
              )
        )
    );

DROP POLICY IF EXISTS resolution_attempts_staff_write ON app.grievance_resolution_attempts;
CREATE POLICY resolution_attempts_staff_write ON app.grievance_resolution_attempts
    FOR ALL TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.grievances g
            JOIN app.staff_assignments sa
              ON sa.user_id = app.current_actor_id()
             AND sa.is_active = true
            WHERE g.id = app.grievance_resolution_attempts.grievance_id
              AND (
                  sa.role = 'admin'
                  OR (
                      g.department_id IS NOT NULL
                      AND sa.department_id = g.department_id
                      AND (sa.jurisdiction_id IS NULL OR g.jurisdiction_id = sa.jurisdiction_id)
                      AND (g.is_sensitive = false OR g.assigned_officer_id = app.current_actor_id())
                  )
              )
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM app.grievances g
            JOIN app.staff_assignments sa
              ON sa.user_id = app.current_actor_id()
             AND sa.is_active = true
            WHERE g.id = app.grievance_resolution_attempts.grievance_id
              AND (
                  sa.role = 'admin'
                  OR (
                      g.department_id IS NOT NULL
                      AND sa.department_id = g.department_id
                      AND (sa.jurisdiction_id IS NULL OR g.jurisdiction_id = sa.jurisdiction_id)
                      AND (g.is_sensitive = false OR g.assigned_officer_id = app.current_actor_id())
                  )
              )
        )
    );

-- Lifecycle evidence SELECT: Citizens see their own staged/finalized dispute files and ONLY
-- CASE_PARTICIPANTS resolution evidence. Staff never see CITIZEN_OWNER_STAGED drafts.
DROP POLICY IF EXISTS lifecycle_evidence_select ON app.grievance_lifecycle_evidence;
CREATE POLICY lifecycle_evidence_select ON app.grievance_lifecycle_evidence
    FOR SELECT TO authenticated
    USING (
        deleted_at IS NULL
        AND EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_lifecycle_evidence.grievance_id
              AND (
                  (
                      g.citizen_user_id = app.current_actor_id()
                      AND (
                          (
                              app.grievance_lifecycle_evidence.evidence_purpose = 'DISPUTE_EVIDENCE'
                              AND app.grievance_lifecycle_evidence.uploaded_by = app.current_actor_id()
                          )
                          OR (
                              app.grievance_lifecycle_evidence.upload_state = 'FINALIZED'
                              AND app.grievance_lifecycle_evidence.visibility = 'CASE_PARTICIPANTS'
                          )
                      )
                  )
                  OR EXISTS (
                      SELECT 1 FROM app.staff_assignments sa
                      WHERE sa.user_id = app.current_actor_id()
                        AND sa.is_active = true
                        AND (
                            app.grievance_lifecycle_evidence.evidence_purpose = 'RESOLUTION_EVIDENCE'
                            OR (
                                app.grievance_lifecycle_evidence.evidence_purpose = 'DISPUTE_EVIDENCE'
                                AND app.grievance_lifecycle_evidence.upload_state = 'FINALIZED'
                                AND app.grievance_lifecycle_evidence.visibility = 'CASE_PARTICIPANTS'
                            )
                        )
                        AND (
                            sa.role = 'admin'
                            OR (
                                g.department_id IS NOT NULL
                                AND sa.department_id = g.department_id
                                AND (sa.jurisdiction_id IS NULL OR g.jurisdiction_id = sa.jurisdiction_id)
                                AND (g.is_sensitive = false OR g.assigned_officer_id = app.current_actor_id())
                            )
                        )
                  )
              )
        )
    );

DROP POLICY IF EXISTS lifecycle_evidence_insert ON app.grievance_lifecycle_evidence;
CREATE POLICY lifecycle_evidence_insert ON app.grievance_lifecycle_evidence
    FOR INSERT TO authenticated
    WITH CHECK (
        uploaded_by = app.current_actor_id()
        AND upload_state = 'STAGED'
        AND EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_lifecycle_evidence.grievance_id
              AND (
                  (
                      app.grievance_lifecycle_evidence.evidence_purpose = 'DISPUTE_EVIDENCE'
                      AND app.grievance_lifecycle_evidence.visibility = 'CITIZEN_OWNER_STAGED'
                      AND g.citizen_user_id = app.current_actor_id()
                      AND g.status IN ('RESOLVED', 'CLOSED')
                  )
                  OR (
                      app.grievance_lifecycle_evidence.evidence_purpose = 'RESOLUTION_EVIDENCE'
                      AND app.grievance_lifecycle_evidence.visibility = 'STAFF_ONLY_STAGED'
                      AND EXISTS (
                          SELECT 1 FROM app.staff_assignments sa
                          WHERE sa.user_id = app.current_actor_id()
                            AND sa.is_active = true
                            AND (
                                sa.role = 'admin'
                                OR (
                                    g.department_id IS NOT NULL
                                    AND sa.department_id = g.department_id
                                    AND (sa.jurisdiction_id IS NULL OR g.jurisdiction_id = sa.jurisdiction_id)
                                    AND (g.is_sensitive = false OR g.assigned_officer_id = app.current_actor_id())
                                )
                            )
                      )
                  )
              )
        )
    );

DROP POLICY IF EXISTS lifecycle_evidence_update ON app.grievance_lifecycle_evidence;
CREATE POLICY lifecycle_evidence_update ON app.grievance_lifecycle_evidence
    FOR UPDATE TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_lifecycle_evidence.grievance_id
              AND (
                  (
                      app.grievance_lifecycle_evidence.evidence_purpose = 'DISPUTE_EVIDENCE'
                      AND g.citizen_user_id = app.current_actor_id()
                      AND app.grievance_lifecycle_evidence.upload_state = 'STAGED'
                  )
                  OR EXISTS (
                      SELECT 1 FROM app.staff_assignments sa
                      WHERE sa.user_id = app.current_actor_id()
                        AND sa.is_active = true
                        AND (
                            sa.role = 'admin'
                            OR (
                                g.department_id IS NOT NULL
                                AND sa.department_id = g.department_id
                                AND (sa.jurisdiction_id IS NULL OR g.jurisdiction_id = sa.jurisdiction_id)
                                AND (g.is_sensitive = false OR g.assigned_officer_id = app.current_actor_id())
                            )
                        )
                  )
              )
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_lifecycle_evidence.grievance_id
              AND (
                  (
                      app.grievance_lifecycle_evidence.evidence_purpose = 'DISPUTE_EVIDENCE'
                      AND g.citizen_user_id = app.current_actor_id()
                      AND app.grievance_lifecycle_evidence.uploaded_by = app.current_actor_id()
                  )
                  OR EXISTS (
                      SELECT 1 FROM app.staff_assignments sa
                      WHERE sa.user_id = app.current_actor_id()
                        AND sa.is_active = true
                        AND (
                            sa.role = 'admin'
                            OR (
                                g.department_id IS NOT NULL
                                AND sa.department_id = g.department_id
                                AND (sa.jurisdiction_id IS NULL OR g.jurisdiction_id = sa.jurisdiction_id)
                                AND (g.is_sensitive = false OR g.assigned_officer_id = app.current_actor_id())
                            )
                        )
                  )
              )
        )
    );

DROP POLICY IF EXISTS lifecycle_evidence_staged_delete ON app.grievance_lifecycle_evidence;
CREATE POLICY lifecycle_evidence_staged_delete ON app.grievance_lifecycle_evidence
    FOR DELETE TO authenticated
    USING (
        upload_state = 'STAGED'
        AND uploaded_by = app.current_actor_id()
        AND EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_lifecycle_evidence.grievance_id
              AND (
                  g.citizen_user_id = app.current_actor_id()
                  OR EXISTS (
                      SELECT 1 FROM app.staff_assignments sa
                      WHERE sa.user_id = app.current_actor_id()
                        AND sa.is_active = true
                        AND (
                            sa.role = 'admin'
                            OR (
                                g.department_id IS NOT NULL
                                AND sa.department_id = g.department_id
                                AND (sa.jurisdiction_id IS NULL OR g.jurisdiction_id = sa.jurisdiction_id)
                                AND (g.is_sensitive = false OR g.assigned_officer_id = app.current_actor_id())
                            )
                        )
                  )
              )
        )
    );

-- Optional worker role grants so backend service transactions and cleanup work seamlessly
DO $$
DECLARE
    tbl text;
    phase4r_tables text[] := ARRAY[
        'app.grievance_resolution_attempts',
        'app.grievance_lifecycle_evidence'
    ];
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'loksuno_service_worker') THEN
        FOREACH tbl IN ARRAY phase4r_tables LOOP
            EXECUTE format(
                'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE %s TO loksuno_service_worker',
                tbl
            );
            EXECUTE format('DROP POLICY IF EXISTS backend_worker_scoped_access ON %s', tbl);
            EXECUTE format(
                'CREATE POLICY backend_worker_scoped_access ON %s FOR ALL TO loksuno_service_worker '
                'USING (current_setting(''app.execution_context'', true) = ''backend_worker'') '
                'WITH CHECK (current_setting(''app.execution_context'', true) = ''backend_worker'')',
                tbl
            );
        END LOOP;
    END IF;
END
$$;
