-- Migration 0004: User profiles, safe auth trigger, and server-managed staff assignments
-- Supabase owns auth.users. Client-editable metadata NEVER grants staff privileges.

CREATE TABLE IF NOT EXISTS app.user_profiles (
    id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    display_name text NULL,
    preferred_language text NOT NULL DEFAULT 'en' CHECK (
        preferred_language IN ('en', 'hi', 'mr')
    ),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- Minimal SECURITY DEFINER trigger function with cleared search_path to auto-create profile only.
-- Never assigns roles or staff permissions.
CREATE OR REPLACE FUNCTION app.handle_new_auth_user()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_display_name text;
    v_lang text;
BEGIN
    v_display_name := NULLIF(btrim(new.raw_user_meta_data ->> 'display_name'), '');
    v_lang := CASE
        WHEN (new.raw_user_meta_data ->> 'preferred_language') IN ('en', 'hi', 'mr')
            THEN new.raw_user_meta_data ->> 'preferred_language'
        ELSE 'en'
    END;

    INSERT INTO app.user_profiles (id, display_name, preferred_language)
    VALUES (new.id, v_display_name, v_lang)
    ON CONFLICT (id) DO NOTHING;

    RETURN new;
END;
$$;

REVOKE ALL ON FUNCTION app.handle_new_auth_user() FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        EXECUTE 'REVOKE ALL ON FUNCTION app.handle_new_auth_user() FROM anon';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        EXECUTE 'REVOKE ALL ON FUNCTION app.handle_new_auth_user() FROM authenticated';
    END IF;
END
$$;
REVOKE ALL ON FUNCTION app.handle_new_auth_user() FROM hackfusion_app;

DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created
    AFTER INSERT ON auth.users
    FOR EACH ROW
    EXECUTE FUNCTION app.handle_new_auth_user();

CREATE TABLE IF NOT EXISTS app.staff_assignments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES app.user_profiles(id) ON DELETE CASCADE,
    department_id uuid NOT NULL REFERENCES app.departments(id) ON DELETE RESTRICT,
    jurisdiction_id uuid NULL REFERENCES app.jurisdictions(id) ON DELETE RESTRICT,
    role text NOT NULL CHECK (role IN ('officer', 'supervisor', 'admin')),
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    created_by uuid NULL REFERENCES auth.users(id),
    CONSTRAINT chk_officer_requires_jurisdiction CHECK (
        role <> 'officer' OR jurisdiction_id IS NOT NULL
    )
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_staff_active_with_jurisdiction
    ON app.staff_assignments (user_id, department_id, jurisdiction_id, role)
    WHERE is_active = true AND jurisdiction_id IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_staff_active_dept_wide
    ON app.staff_assignments (user_id, department_id, role)
    WHERE is_active = true AND jurisdiction_id IS NULL;

-- Trusted administrative provisioning function: validates user, department, and jurisdiction mapping.
CREATE OR REPLACE FUNCTION app.provision_staff_assignment(
    p_user_id uuid,
    p_source_department_id text,
    p_jurisdiction_code text,
    p_role text,
    p_created_by uuid DEFAULT NULL
)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_dept_id uuid;
    v_juris_id uuid;
    v_assignment_id uuid;
BEGIN
    IF p_role NOT IN ('officer', 'supervisor', 'admin') THEN
        RAISE EXCEPTION 'Invalid staff role: %', p_role;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM auth.users WHERE id = p_user_id) THEN
        RAISE EXCEPTION 'Target auth.users record % does not exist', p_user_id;
    END IF;

    INSERT INTO app.user_profiles (id)
    VALUES (p_user_id)
    ON CONFLICT (id) DO NOTHING;

    SELECT id INTO v_dept_id
    FROM app.departments
    WHERE source_department_id = p_source_department_id;

    IF v_dept_id IS NULL THEN
        RAISE EXCEPTION 'Unknown source_department_id: %', p_source_department_id;
    END IF;

    IF p_jurisdiction_code IS NOT NULL THEN
        SELECT j.id INTO v_juris_id
        FROM app.jurisdictions j
        JOIN app.department_jurisdictions dj
          ON dj.jurisdiction_id = j.id
         AND dj.department_id = v_dept_id
        WHERE j.jurisdiction_code = p_jurisdiction_code;

        IF v_juris_id IS NULL THEN
            RAISE EXCEPTION 'Jurisdiction % is not mapped to department %',
                p_jurisdiction_code, p_source_department_id;
        END IF;
    ELSIF p_role = 'officer' THEN
        RAISE EXCEPTION 'Officer role requires a non-NULL jurisdiction_code';
    END IF;

    INSERT INTO app.staff_assignments (
        user_id, department_id, jurisdiction_id, role, is_active, created_by
    )
    VALUES (p_user_id, v_dept_id, v_juris_id, p_role, true, p_created_by)
    RETURNING id INTO v_assignment_id;

    RETURN v_assignment_id;
END;
$$;

REVOKE ALL ON FUNCTION app.provision_staff_assignment(uuid, text, text, text, uuid) FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        EXECUTE 'REVOKE ALL ON FUNCTION app.provision_staff_assignment(uuid, text, text, text, uuid) FROM anon';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        EXECUTE 'REVOKE ALL ON FUNCTION app.provision_staff_assignment(uuid, text, text, text, uuid) FROM authenticated';
    END IF;
END
$$;
REVOKE ALL ON FUNCTION app.provision_staff_assignment(uuid, text, text, text, uuid) FROM hackfusion_app;
