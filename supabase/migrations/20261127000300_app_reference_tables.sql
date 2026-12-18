-- Migration 0003: Normalized reference & historical RAG tables in app schema

CREATE TABLE IF NOT EXISTS app.departments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_department_id text NOT NULL UNIQUE,
    department_name text NOT NULL,
    service_scope text NOT NULL,
    jurisdiction_type text NOT NULL,
    contact_email_demo text,
    contact_channel_demo text,
    mock_webhook_id text,
    is_real_contact boolean NOT NULL DEFAULT false,
    notes text,
    is_exempt_24x7 boolean NOT NULL DEFAULT false,
    source_batch_id uuid REFERENCES source_raw.import_batches(id),
    source_sha256 text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.jurisdictions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    jurisdiction_code text NOT NULL UNIQUE,
    name text NOT NULL,
    jurisdiction_level text NOT NULL CHECK (
        jurisdiction_level IN ('DISTRICT', 'TALUKA', 'WARD', 'ZONE')
    ),
    parent_jurisdiction_id uuid NULL REFERENCES app.jurisdictions(id),
    boundary extensions.geography(MultiPolygon, 4326) NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT chk_jurisdiction_no_self_parent CHECK (
        parent_jurisdiction_id IS NULL OR parent_jurisdiction_id <> id
    )
);

CREATE TABLE IF NOT EXISTS app.department_jurisdictions (
    department_id uuid NOT NULL REFERENCES app.departments(id) ON DELETE CASCADE,
    jurisdiction_id uuid NOT NULL REFERENCES app.jurisdictions(id) ON DELETE CASCADE,
    source_batch_id uuid REFERENCES source_raw.import_batches(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (department_id, jurisdiction_id)
);

CREATE TABLE IF NOT EXISTS app.category_master (
    category_id text PRIMARY KEY,
    category_name text NOT NULL,
    subcategory text NOT NULL,
    responsible_department_id uuid NOT NULL REFERENCES app.departments(id),
    source_department_id text NOT NULL REFERENCES app.departments(source_department_id),
    default_assignee_label text NOT NULL,
    sla_days integer NOT NULL CHECK (sla_days > 0),
    sensitive boolean NOT NULL,
    identity_hiding boolean NOT NULL,
    default_priority text NOT NULL CHECK (
        default_priority IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')
    ),
    auto_resolution_allowed boolean NOT NULL,
    policy_note text NOT NULL,
    source_batch_id uuid REFERENCES source_raw.import_batches(id),
    source_sha256 text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT chk_category_sensitive_no_auto_resolve CHECK (
        NOT (sensitive = true AND auto_resolution_allowed = true)
    )
);

CREATE TABLE IF NOT EXISTS app.historical_grievances (
    grievance_id text PRIMARY KEY,
    category_id text NOT NULL REFERENCES app.category_master(category_id),
    department_id uuid NOT NULL REFERENCES app.departments(id),
    source_department_id text NOT NULL REFERENCES app.departments(source_department_id),
    jurisdiction_id uuid NULL REFERENCES app.jurisdictions(id),
    complaint_text text NOT NULL,
    broad_location_taluka text NOT NULL,
    broad_location_locality text NOT NULL,
    submission_date date NOT NULL,
    resolution_date date NULL,
    status text NOT NULL CHECK (
        status IN ('Submitted', 'In Progress', 'Resolved', 'Closed')
    ),
    resolution_text text NULL,
    citizen_feedback text NULL,
    priority text NOT NULL CHECK (
        priority IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')
    ),
    sla_days integer NOT NULL CHECK (sla_days > 0),
    sensitive boolean NOT NULL,
    identity_hiding boolean NOT NULL,
    resolution_actor text NOT NULL CHECK (
        resolution_actor IN ('AI_SYSTEM_DEMO', 'HUMAN_OFFICER', 'NOT_RESOLVED')
    ),
    ai_auto_closed boolean NOT NULL,
    data_origin text NOT NULL CHECK (data_origin = 'SYNTHETIC_DEMO'),
    source_batch_id uuid NOT NULL REFERENCES source_raw.import_batches(id),
    source_row_number integer NOT NULL CHECK (source_row_number >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT chk_historical_sensitive_not_ai_closed CHECK (
        NOT (sensitive = true AND ai_auto_closed = true)
    )
);

-- Versioned embeddings table; ANN index intentionally deferred until embedding model & dimensions are selected.
CREATE TABLE IF NOT EXISTS app.historical_embeddings (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    historical_grievance_id text NOT NULL REFERENCES app.historical_grievances(grievance_id) ON DELETE CASCADE,
    model_name text NOT NULL,
    model_version text NOT NULL,
    dimensions integer NOT NULL CHECK (dimensions > 0),
    embedding extensions.vector NOT NULL,
    content_sha256 text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (historical_grievance_id, model_name, model_version)
);
