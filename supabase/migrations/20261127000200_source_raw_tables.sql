-- Migration 0002: Raw source CSV ingestion schema (source_raw)
-- Preserves original uploaded CSV values and import batch audit metadata.
-- Intentionally NOT exposed via the Supabase Data API (PostgREST).

CREATE TABLE IF NOT EXISTS source_raw.import_batches (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    dataset_name text NOT NULL CHECK (
        dataset_name IN ('category_master', 'grievance_history', 'department_directory')
    ),
    source_file_name text NOT NULL,
    file_sha256 text NOT NULL CHECK (file_sha256 ~ '^[0-9a-f]{64}$'),
    imported_at timestamptz NOT NULL DEFAULT now(),
    expected_record_count integer NOT NULL CHECK (expected_record_count >= 0),
    actual_imported_count integer NOT NULL DEFAULT 0 CHECK (actual_imported_count >= 0),
    import_status text NOT NULL CHECK (
        import_status IN (
            'STARTED',
            'COMPLETED',
            'FAILED',
            'SKIPPED_UNCHANGED',
            'CHECKSUM_CONFLICT'
        )
    ),
    validation_errors jsonb NOT NULL DEFAULT '[]'::jsonb
);

CREATE TABLE IF NOT EXISTS source_raw.raw_department_directory (
    batch_id uuid NOT NULL REFERENCES source_raw.import_batches(id) ON DELETE CASCADE,
    source_row_number integer NOT NULL CHECK (source_row_number >= 1),
    department_id text NOT NULL,
    department_name text NOT NULL,
    service_scope text NOT NULL,
    jurisdiction_type text NOT NULL,
    jurisdiction_mapping text NOT NULL,
    contact_email_demo text NOT NULL,
    contact_channel text NOT NULL,
    mock_webhook_id text NOT NULL,
    is_real_contact text NOT NULL,
    notes text NOT NULL,
    ingested_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (batch_id, source_row_number)
);

CREATE TABLE IF NOT EXISTS source_raw.raw_category_master (
    batch_id uuid NOT NULL REFERENCES source_raw.import_batches(id) ON DELETE CASCADE,
    source_row_number integer NOT NULL CHECK (source_row_number >= 1),
    category_id text NOT NULL,
    category text NOT NULL,
    subcategory text NOT NULL,
    responsible_department_id text NOT NULL,
    responsible_department text NOT NULL,
    default_assignee text NOT NULL,
    sla_days text NOT NULL,
    sensitive text NOT NULL,
    identity_hiding text NOT NULL,
    default_priority text NOT NULL,
    auto_resolution_allowed text NOT NULL,
    policy_note text NOT NULL,
    ingested_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (batch_id, source_row_number)
);

CREATE TABLE IF NOT EXISTS source_raw.raw_grievance_history (
    batch_id uuid NOT NULL REFERENCES source_raw.import_batches(id) ON DELETE CASCADE,
    source_row_number integer NOT NULL CHECK (source_row_number >= 1),
    grievance_id text NOT NULL,
    complaint_text text NOT NULL,
    category_id text NOT NULL,
    category text NOT NULL,
    subcategory text NOT NULL,
    department_id text NOT NULL,
    broad_location_taluka text NOT NULL,
    broad_location_locality text NOT NULL,
    submission_date text NOT NULL,
    resolution_date text NOT NULL,
    status text NOT NULL,
    resolution_text text NOT NULL,
    citizen_feedback text NOT NULL,
    priority text NOT NULL,
    sla_days text NOT NULL,
    sensitive text NOT NULL,
    identity_hiding text NOT NULL,
    resolution_actor text NOT NULL,
    ai_auto_closed text NOT NULL,
    data_origin text NOT NULL,
    ingested_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (batch_id, source_row_number)
);
