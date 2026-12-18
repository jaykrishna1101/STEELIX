-- POC-01: Disposable extensions & security test model
-- IMPORTANT: For isolated development / local Supabase testing ONLY.
-- Uses poc01_ prefixes exclusively. Do NOT treat as final HackFusion schema.

CREATE SCHEMA IF NOT EXISTS extensions;
CREATE EXTENSION IF NOT EXISTS postgis WITH SCHEMA extensions;
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;

-- Minimal roles to verify non-superuser RLS behaviour in PostgreSQL / Supabase
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'poc01_anon') THEN
        CREATE ROLE poc01_anon NOLOGIN NOBYPASSRLS;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'poc01_authenticated') THEN
        CREATE ROLE poc01_authenticated NOLOGIN NOBYPASSRLS;
    END IF;
END
$$;

CREATE TABLE IF NOT EXISTS public.poc01_departments (
    id uuid PRIMARY KEY,
    code text NOT NULL UNIQUE,
    name text NOT NULL
);

CREATE TABLE IF NOT EXISTS public.poc01_jurisdictions (
    id uuid PRIMARY KEY,
    department_id uuid NOT NULL REFERENCES public.poc01_departments(id),
    code text NOT NULL UNIQUE,
    boundary extensions.geometry(Polygon, 4326) NOT NULL
);

-- Server-managed role/scope mapping (never derived from user-editable JWT metadata)
CREATE TABLE IF NOT EXISTS public.poc01_staff_assignments (
    user_id uuid PRIMARY KEY,
    role text NOT NULL CHECK (role IN ('officer', 'supervisor')),
    department_id uuid NULL REFERENCES public.poc01_departments(id),
    jurisdiction_id uuid NULL REFERENCES public.poc01_jurisdictions(id)
);

CREATE TABLE IF NOT EXISTS public.poc01_grievances (
    id uuid PRIMARY KEY,
    citizen_user_id uuid NOT NULL,
    department_id uuid NULL REFERENCES public.poc01_departments(id),
    jurisdiction_id uuid NULL REFERENCES public.poc01_jurisdictions(id),
    assigned_officer_id uuid NULL,
    is_sensitive boolean NOT NULL DEFAULT false,
    status text NOT NULL DEFAULT 'SUBMITTED',
    title text NOT NULL,
    location extensions.geometry(Point, 4326) NOT NULL,
    embedding extensions.vector(4) NOT NULL
);

CREATE TABLE IF NOT EXISTS public.poc01_grievance_sensitive_details (
    grievance_id uuid PRIMARY KEY REFERENCES public.poc01_grievances(id) ON DELETE CASCADE,
    reporter_phone text NOT NULL,
    private_narrative text NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_poc01_grievances_citizen
    ON public.poc01_grievances (citizen_user_id);

CREATE INDEX IF NOT EXISTS idx_poc01_grievances_dept_juris
    ON public.poc01_grievances (department_id, jurisdiction_id);

CREATE INDEX IF NOT EXISTS idx_poc01_grievances_assigned
    ON public.poc01_grievances (assigned_officer_id);

CREATE INDEX IF NOT EXISTS idx_poc01_grievances_location_gist
    ON public.poc01_grievances USING GIST (location);

CREATE INDEX IF NOT EXISTS idx_poc01_grievances_embedding_hnsw
    ON public.poc01_grievances USING hnsw (embedding extensions.vector_cosine_ops);
