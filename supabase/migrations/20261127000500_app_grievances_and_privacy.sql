-- Migration 0005: Live grievances, restricted private details, GPS locations, attachments, history & assignments

CREATE TABLE IF NOT EXISTS app.grievances (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tracking_ref text NOT NULL UNIQUE,
    citizen_user_id uuid NOT NULL REFERENCES app.user_profiles(id),
    category_id text NOT NULL REFERENCES app.category_master(category_id),
    department_id uuid NOT NULL REFERENCES app.departments(id),
    jurisdiction_id uuid NULL REFERENCES app.jurisdictions(id),
    assigned_officer_id uuid NULL REFERENCES app.user_profiles(id),
    status text NOT NULL DEFAULT 'DRAFT' CHECK (
        status IN (
            'DRAFT',
            'SUBMITTED',
            'TRIAGE_PENDING',
            'NEEDS_CLARIFICATION',
            'ASSIGNED',
            'IN_PROGRESS',
            'RESOLUTION_PENDING_REVIEW',
            'RESOLVED',
            'REOPENED',
            'CLOSED'
        )
    ),
    priority text NOT NULL CHECK (priority IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')),
    is_sensitive boolean NOT NULL,
    identity_hiding boolean NOT NULL,
    auto_resolution_allowed boolean NOT NULL,
    title text NOT NULL,
    public_summary text NOT NULL,
    broad_taluka text NULL,
    broad_locality text NULL,
    preferred_language text NOT NULL DEFAULT 'en' CHECK (
        preferred_language IN ('en', 'hi', 'mr')
    ),
    sla_due_at timestamptz NULL,
    critical_ack_due_at timestamptz NULL,
    sla_calendar_version text NULL,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    resolved_at timestamptz NULL,
    closed_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT chk_grievance_sensitive_no_auto_resolve CHECK (
        NOT (is_sensitive = true AND auto_resolution_allowed = true)
    ),
    CONSTRAINT chk_grievance_closed_after_resolved CHECK (
        closed_at IS NULL OR status = 'CLOSED'
    )
);

-- Enforce authoritative category_master policy values at the database boundary.
CREATE OR REPLACE FUNCTION app.enforce_grievance_category_policy()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_cat app.category_master%ROWTYPE;
BEGIN
    SELECT * INTO v_cat
    FROM app.category_master
    WHERE category_id = new.category_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Unknown category_id: %', new.category_id;
    END IF;

    IF TG_OP = 'INSERT' OR new.category_id IS DISTINCT FROM old.category_id THEN
        new.department_id := v_cat.responsible_department_id;
        new.is_sensitive := v_cat.sensitive;
        new.identity_hiding := v_cat.identity_hiding;
        new.auto_resolution_allowed := v_cat.auto_resolution_allowed;
        IF new.priority IS NULL THEN
            new.priority := v_cat.default_priority;
        END IF;
    ELSE
        -- Prevent relaxing sensitive, identity-hiding, or auto-resolution flags below category policy
        IF v_cat.sensitive AND NOT new.is_sensitive THEN
            RAISE EXCEPTION 'Cannot weaken sensitive flag for category %', new.category_id;
        END IF;
        IF v_cat.identity_hiding AND NOT new.identity_hiding THEN
            RAISE EXCEPTION 'Cannot weaken identity_hiding flag for category %', new.category_id;
        END IF;
        IF NOT v_cat.auto_resolution_allowed AND new.auto_resolution_allowed THEN
            RAISE EXCEPTION 'Cannot enable auto_resolution_allowed for category %', new.category_id;
        END IF;
    END IF;

    new.updated_at := now();
    RETURN new;
END;
$$;

REVOKE ALL ON FUNCTION app.enforce_grievance_category_policy() FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        EXECUTE 'REVOKE ALL ON FUNCTION app.enforce_grievance_category_policy() FROM anon';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        EXECUTE 'REVOKE ALL ON FUNCTION app.enforce_grievance_category_policy() FROM authenticated';
    END IF;
END
$$;
REVOKE ALL ON FUNCTION app.enforce_grievance_category_policy() FROM hackfusion_app;

DROP TRIGGER IF EXISTS trg_enforce_grievance_category_policy ON app.grievances;
CREATE TRIGGER trg_enforce_grievance_category_policy
    BEFORE INSERT OR UPDATE ON app.grievances
    FOR EACH ROW
    EXECUTE FUNCTION app.enforce_grievance_category_policy();

CREATE TABLE IF NOT EXISTS app.grievance_private_details (
    grievance_id uuid PRIMARY KEY REFERENCES app.grievances(id) ON DELETE CASCADE,
    raw_complaint_text text NOT NULL,
    confirmed_structured_draft jsonb NULL,
    reporter_display_name text NULL,
    reporter_contact_hint text NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.grievance_locations (
    grievance_id uuid PRIMARY KEY REFERENCES app.grievances(id) ON DELETE CASCADE,
    exact_point extensions.geography(Point, 4326) NULL,
    location_source text NOT NULL DEFAULT 'UNKNOWN' CHECK (
        location_source IN ('BROWSER_GPS_CONFIRMED', 'LOCALITY_FALLBACK', 'UNKNOWN')
    ),
    accuracy_metres double precision NULL CHECK (
        accuracy_metres IS NULL OR accuracy_metres >= 0
    ),
    consent_granted_at timestamptz NULL,
    captured_at timestamptz NULL,
    confirmed_by_citizen_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT chk_gps_requires_consent_and_confirmation CHECK (
        location_source <> 'BROWSER_GPS_CONFIRMED'
        OR (
            exact_point IS NOT NULL
            AND consent_granted_at IS NOT NULL
            AND confirmed_by_citizen_at IS NOT NULL
        )
    )
);

-- Metadata only: attachment binaries live in private Supabase Storage, never Postgres bytea.
CREATE TABLE IF NOT EXISTS app.grievance_attachments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    uploaded_by uuid NOT NULL REFERENCES app.user_profiles(id),
    storage_bucket text NOT NULL,
    storage_object_key text NOT NULL UNIQUE,
    original_filename text NOT NULL,
    declared_mime_type text NOT NULL,
    verified_mime_type text NULL,
    file_size_bytes bigint NOT NULL CHECK (file_size_bytes > 0),
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    scan_status text NOT NULL DEFAULT 'QUARANTINED' CHECK (
        scan_status IN ('QUARANTINED', 'CLEAN', 'REJECTED', 'SCAN_UNAVAILABLE')
    ),
    visibility text NOT NULL DEFAULT 'CASE_RESTRICTED' CHECK (
        visibility IN ('OWNER_ONLY', 'CASE_RESTRICTED')
    ),
    deleted_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.grievance_status_history (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    from_status text NULL,
    to_status text NOT NULL CHECK (
        to_status IN (
            'DRAFT',
            'SUBMITTED',
            'TRIAGE_PENDING',
            'NEEDS_CLARIFICATION',
            'ASSIGNED',
            'IN_PROGRESS',
            'RESOLUTION_PENDING_REVIEW',
            'RESOLVED',
            'REOPENED',
            'CLOSED'
        )
    ),
    changed_by_user_id uuid NULL REFERENCES app.user_profiles(id),
    actor_kind text NOT NULL CHECK (
        actor_kind IN ('citizen', 'officer', 'supervisor', 'agent', 'system')
    ),
    reason_code text NOT NULL,
    safe_note text NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.grievance_assignments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    department_id uuid NOT NULL REFERENCES app.departments(id),
    jurisdiction_id uuid NULL REFERENCES app.jurisdictions(id),
    assigned_officer_id uuid NULL REFERENCES app.user_profiles(id),
    assigned_by_user_id uuid NULL REFERENCES app.user_profiles(id),
    assignment_reason text NOT NULL,
    effective_from timestamptz NOT NULL DEFAULT now(),
    effective_to timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
