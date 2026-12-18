-- Storage RLS Policies for Private Bucket `Greviance_uploads` (UNAPPLIED)
-- Run via Supabase Dashboard SQL Editor as Project Owner AFTER:
--   1. Manually creating private bucket `Greviance_uploads`
--      (10 MB limit; image/jpeg, image/png, image/webp, application/pdf).
--   2. Applying `supabase/migrations/20261129000100_c1_evidence_attachments.sql`
--      so `app.storage_citizen_owns_grievance(text)` exists.
--
-- Object key convention enforced:
--   {user_id}/{grievance_id}/{uuid}.{ext}
-- Policies enforce BOTH:
--   1. Folder segment [1] equals auth.uid()::text (and object filename matches UUID + allowed ext)
--   2. Folder segment [2] is a grievance in app.grievances owned by auth.uid()
--
-- C1 Scope Note:
--   Assigned-officer Storage read access is intentionally DEFERRED to the Officer Triage milestone.
--   Only the authenticated citizen grievance owner can insert, select/sign, or delete objects in C1.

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

-- =============================================================================
-- Rollback Reference:
-- DROP POLICY IF EXISTS c1_evidence_owner_delete ON storage.objects;
-- DROP POLICY IF EXISTS c1_evidence_owner_select ON storage.objects;
-- DROP POLICY IF EXISTS c1_evidence_owner_or_assigned_select ON storage.objects;
-- DROP POLICY IF EXISTS c1_evidence_owner_insert ON storage.objects;
-- =============================================================================
