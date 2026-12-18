-- Migration 0006: Incident clustering (without merging individual grievances) and SLA calendars

CREATE TABLE IF NOT EXISTS app.incidents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    incident_ref text NOT NULL UNIQUE,
    title text NOT NULL,
    department_id uuid NOT NULL REFERENCES app.departments(id),
    jurisdiction_id uuid NULL REFERENCES app.jurisdictions(id),
    status text NOT NULL DEFAULT 'OPEN' CHECK (
        status IN ('OPEN', 'MONITORING', 'RESOLVED', 'CLOSED')
    ),
    severity text NOT NULL DEFAULT 'MEDIUM' CHECK (
        severity IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')
    ),
    created_by_user_id uuid NOT NULL REFERENCES app.user_profiles(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- Individual grievances preserve separate IDs, status, and SLA clocks.
CREATE TABLE IF NOT EXISTS app.incident_grievance_links (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    incident_id uuid NOT NULL REFERENCES app.incidents(id) ON DELETE CASCADE,
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    link_status text NOT NULL DEFAULT 'PROPOSED' CHECK (
        link_status IN ('PROPOSED', 'LINKED', 'REJECTED', 'UNLINKED')
    ),
    signal_summary jsonb NOT NULL DEFAULT '{}'::jsonb,
    reviewed_by_user_id uuid NULL REFERENCES app.user_profiles(id),
    reviewed_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (incident_id, grievance_id)
);

CREATE TABLE IF NOT EXISTS app.department_sla_calendars (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    department_id uuid NOT NULL REFERENCES app.departments(id) ON DELETE CASCADE,
    calendar_code text NOT NULL,
    calendar_version text NOT NULL,
    timezone text NOT NULL DEFAULT 'Asia/Kolkata',
    -- ISO weekday numbers: 1=Mon .. 7=Sun (Mon-Fri default per DEC-027; 1..7 for 24x7 exempt depts)
    working_days smallint[] NOT NULL DEFAULT '{1,2,3,4,5}',
    is_24x7_exempt boolean NOT NULL DEFAULT false,
    effective_from date NOT NULL,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (department_id, calendar_code, calendar_version),
    CONSTRAINT chk_working_days_non_empty CHECK (array_length(working_days, 1) >= 1)
);

CREATE TABLE IF NOT EXISTS app.holiday_calendars (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    calendar_scope text NOT NULL DEFAULT 'MAHARASHTRA_STATE',
    calendar_version text NOT NULL,
    holiday_date date NOT NULL,
    holiday_name text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (calendar_scope, calendar_version, holiday_date)
);
