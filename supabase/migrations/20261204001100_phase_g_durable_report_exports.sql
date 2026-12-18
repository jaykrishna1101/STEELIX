-- Phase G: Durable Cross-Process Report Export Metadata & Storage Pointers

ALTER TABLE app.report_export_jobs
    ADD COLUMN IF NOT EXISTS filename text NULL,
    ADD COLUMN IF NOT EXISTS mime_type text NULL,
    ADD COLUMN IF NOT EXISTS byte_size bigint NULL,
    ADD COLUMN IF NOT EXISTS selected_fields text[] NOT NULL DEFAULT ARRAY[]::text[],
    ADD COLUMN IF NOT EXISTS storage_object_key text NULL;

GRANT SELECT, INSERT ON TABLE app.report_export_jobs TO authenticated;

DROP POLICY IF EXISTS report_export_jobs_owner_insert ON app.report_export_jobs;
CREATE POLICY report_export_jobs_owner_insert
    ON app.report_export_jobs
    FOR INSERT
    TO authenticated
    WITH CHECK (owner_user_id = app.current_actor_id());

DROP POLICY IF EXISTS report_export_jobs_owner_select ON app.report_export_jobs;
CREATE POLICY report_export_jobs_owner_select
    ON app.report_export_jobs
    FOR SELECT
    TO authenticated
    USING (owner_user_id = app.current_actor_id());
