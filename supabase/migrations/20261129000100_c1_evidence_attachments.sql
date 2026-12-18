-- Migration C1 (UNAPPLIED — requires DB-owner review & execution via SUPABASE_MIGRATION_DATABASE_URL)
-- Extends existing app.grievance_attachments (created in 20261127000500) for C1 evidence security,
-- size/MIME invariants, active-attachment indexing, citizen soft-delete RLS, and a secure
-- Storage ownership helper predicate (`app.storage_citizen_owns_grievance`).

ALTER TABLE app.grievance_attachments
    ADD COLUMN IF NOT EXISTS exif_stripped boolean NOT NULL DEFAULT false;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_grievance_attachments_max_10mb'
    ) THEN
        ALTER TABLE app.grievance_attachments
            ADD CONSTRAINT chk_grievance_attachments_max_10mb
            CHECK (file_size_bytes > 0 AND file_size_bytes <= 10485760);
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_grievance_attachments_allowed_mime'
    ) THEN
        ALTER TABLE app.grievance_attachments
            ADD CONSTRAINT chk_grievance_attachments_allowed_mime
            CHECK (
                verified_mime_type IS NULL
                OR verified_mime_type IN (
                    'image/jpeg',
                    'image/png',
                    'image/webp',
                    'application/pdf'
                )
            );
    END IF;
END
$$;

CREATE INDEX IF NOT EXISTS idx_grievance_attachments_grievance_active
    ON app.grievance_attachments (grievance_id, created_at DESC)
    WHERE deleted_at IS NULL;

-- Permit citizens to soft-delete their own attachments by setting deleted_at only.
GRANT UPDATE (deleted_at) ON app.grievance_attachments TO authenticated;

DROP POLICY IF EXISTS grievance_attachments_citizen_soft_delete ON app.grievance_attachments;
CREATE POLICY grievance_attachments_citizen_soft_delete ON app.grievance_attachments
    FOR UPDATE TO authenticated
    USING (
        uploaded_by = app.current_actor_id()
        AND deleted_at IS NULL
        AND EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_attachments.grievance_id
              AND g.citizen_user_id = app.current_actor_id()
        )
    )
    WITH CHECK (
        uploaded_by = app.current_actor_id()
        AND deleted_at IS NOT NULL
        AND EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_attachments.grievance_id
              AND g.citizen_user_id = app.current_actor_id()
        )
    );

-- Minimal fail-closed Storage RLS ownership predicate.
-- Why needed: Supabase Storage sets `request.jwt.claims` JSON (`auth.uid()`), whereas
-- `app.current_actor_id()` reads `request.jwt.claim.sub` only. A direct EXISTS query against
-- `app.grievances` inside `storage.objects` RLS would therefore evaluate `app.current_actor_id()`
-- as NULL under Storage requests and deny valid citizen uploads/reads/deletes.
-- This SECURITY DEFINER helper reads `auth.uid()` internally (no spoofable user argument)
-- and leaves existing `app.grievances` RLS policies completely unchanged.
CREATE OR REPLACE FUNCTION app.storage_citizen_owns_grievance(p_grievance_id text)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = app, auth, pg_temp
AS $$
    SELECT CASE
        WHEN auth.uid() IS NULL OR p_grievance_id IS NULL THEN false
        WHEN p_grievance_id !~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
            THEN false
        ELSE EXISTS (
            SELECT 1
            FROM app.grievances g
            WHERE g.id = p_grievance_id::uuid
              AND g.citizen_user_id = auth.uid()
        )
    END;
$$;

REVOKE ALL ON FUNCTION app.storage_citizen_owns_grievance(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.storage_citizen_owns_grievance(text) TO authenticated;

-- =============================================================================
-- Rollback Reference (if migration must be reverted cleanly):
-- REVOKE EXECUTE ON FUNCTION app.storage_citizen_owns_grievance(text) FROM authenticated;
-- DROP FUNCTION IF EXISTS app.storage_citizen_owns_grievance(text);
-- DROP POLICY IF EXISTS grievance_attachments_citizen_soft_delete ON app.grievance_attachments;
-- REVOKE UPDATE (deleted_at) ON app.grievance_attachments FROM authenticated;
-- DROP INDEX IF EXISTS app.idx_grievance_attachments_grievance_active;
-- ALTER TABLE app.grievance_attachments DROP CONSTRAINT IF EXISTS chk_grievance_attachments_allowed_mime;
-- ALTER TABLE app.grievance_attachments DROP CONSTRAINT IF EXISTS chk_grievance_attachments_max_10mb;
-- ALTER TABLE app.grievance_attachments DROP COLUMN IF EXISTS exif_stripped;
-- =============================================================================
