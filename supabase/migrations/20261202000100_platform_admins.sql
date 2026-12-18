-- Migration: Global Platform Administrators & Secure Admin Directory/Provisioning RPCs
-- Supports separate /admin/login + /admin user & officer management without modifying
-- department-scoped app.staff_assignments semantics.

CREATE TABLE IF NOT EXISTS app.platform_admins (
    user_id uuid PRIMARY KEY REFERENCES app.user_profiles(id) ON DELETE CASCADE,
    is_active boolean NOT NULL DEFAULT true,
    granted_by uuid NULL REFERENCES auth.users(id),
    notes text NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

REVOKE ALL ON TABLE app.platform_admins FROM PUBLIC;
REVOKE ALL ON TABLE app.platform_admins FROM anon;
GRANT SELECT ON TABLE app.platform_admins TO authenticated;

ALTER TABLE app.platform_admins ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.platform_admins FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS platform_admins_self_select ON app.platform_admins;
CREATE POLICY platform_admins_self_select ON app.platform_admins
    FOR SELECT TO authenticated
    USING (user_id = app.current_actor_id());

-- Helper: Verify caller is an active platform administrator
CREATE OR REPLACE FUNCTION app.admin_is_active()
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM app.platform_admins pa
        WHERE pa.user_id = app.current_actor_id()
          AND pa.is_active = true
    );
$$;

REVOKE ALL ON FUNCTION app.admin_is_active() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.admin_is_active() FROM anon;
GRANT EXECUTE ON FUNCTION app.admin_is_active() TO authenticated;

-- Summary counts for /admin dashboard cards
CREATE OR REPLACE FUNCTION app.admin_get_user_summary()
RETURNS TABLE (
    total_users bigint,
    total_officers bigint,
    active_officers bigint
)
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    IF NOT app.admin_is_active() THEN
        RAISE EXCEPTION 'Active platform administrator access required.'
            USING ERRCODE = '42501';
    END IF;

    RETURN QUERY
    SELECT
        (SELECT COUNT(*) FROM auth.users)::bigint AS total_users,
        (SELECT COUNT(DISTINCT sa.user_id) FROM app.staff_assignments sa WHERE sa.role = 'officer')::bigint AS total_officers,
        (SELECT COUNT(DISTINCT sa.user_id) FROM app.staff_assignments sa WHERE sa.role = 'officer' AND sa.is_active = true)::bigint AS active_officers;
END;
$$;

REVOKE ALL ON FUNCTION app.admin_get_user_summary() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.admin_get_user_summary() FROM anon;
GRANT EXECUTE ON FUNCTION app.admin_get_user_summary() TO authenticated;

-- Paginated, filterable user and officer listing for /admin
CREATE OR REPLACE FUNCTION app.admin_list_users_and_officers(
    p_user_type text DEFAULT 'all',
    p_officer_status text DEFAULT 'all',
    p_department_id uuid DEFAULT NULL,
    p_jurisdiction_id uuid DEFAULT NULL,
    p_search text DEFAULT NULL,
    p_limit int DEFAULT 20,
    p_offset int DEFAULT 0
)
RETURNS TABLE (
    user_id uuid,
    display_name text,
    email text,
    user_type text,
    department_id uuid,
    department_name text,
    jurisdiction_id uuid,
    jurisdiction_name text,
    status text,
    assignment_id uuid,
    created_at timestamptz,
    total_count bigint
)
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_search text := NULLIF(btrim(p_search), '');
    v_limit int := GREATEST(1, LEAST(COALESCE(p_limit, 20), 100));
    v_offset int := GREATEST(0, COALESCE(p_offset, 0));
BEGIN
    IF NOT app.admin_is_active() THEN
        RAISE EXCEPTION 'Active platform administrator access required.'
            USING ERRCODE = '42501';
    END IF;

    RETURN QUERY
    WITH officer_rows AS (
        SELECT DISTINCT ON (sa.user_id)
            sa.id AS assignment_id,
            sa.user_id,
            sa.department_id,
            sa.jurisdiction_id,
            sa.is_active AS officer_active,
            sa.updated_at AS assignment_updated_at
        FROM app.staff_assignments sa
        WHERE sa.role = 'officer'
        ORDER BY sa.user_id, sa.is_active DESC, sa.updated_at DESC, sa.created_at DESC
    ),
    joined AS (
        SELECT
            u.id AS user_id,
            COALESCE(NULLIF(btrim(up.display_name), ''), split_part(COALESCE(u.email::text, ''), '@', 1), u.id::text) AS display_name,
            COALESCE(u.email::text, '') AS email,
            CASE WHEN o.assignment_id IS NOT NULL THEN 'Officer' ELSE 'Citizen' END AS user_type,
            o.department_id,
            d.department_name,
            o.jurisdiction_id,
            j.name AS jurisdiction_name,
            CASE
                WHEN u.email_confirmed_at IS NULL AND u.invited_at IS NOT NULL THEN 'Pending'
                WHEN o.assignment_id IS NOT NULL AND o.officer_active = true THEN 'Active'
                WHEN o.assignment_id IS NOT NULL AND o.officer_active = false THEN 'Inactive'
                ELSE 'Active'
            END AS status,
            o.assignment_id,
            u.created_at
        FROM auth.users u
        LEFT JOIN app.user_profiles up ON up.id = u.id
        LEFT JOIN officer_rows o ON o.user_id = u.id
        LEFT JOIN app.departments d ON d.id = o.department_id
        LEFT JOIN app.jurisdictions j ON j.id = o.jurisdiction_id
    ),
    filtered AS (
        SELECT *
        FROM joined j
        WHERE (
            p_user_type = 'all'
            OR (p_user_type = 'citizen' AND j.user_type = 'Citizen')
            OR (p_user_type = 'officer' AND j.user_type = 'Officer')
        )
        AND (
            p_officer_status = 'all'
            OR (p_officer_status = 'active' AND j.user_type = 'Officer' AND j.status = 'Active')
            OR (p_officer_status = 'inactive' AND j.user_type = 'Officer' AND j.status = 'Inactive')
        )
        AND (p_department_id IS NULL OR j.department_id = p_department_id)
        AND (p_jurisdiction_id IS NULL OR j.jurisdiction_id = p_jurisdiction_id)
        AND (
            v_search IS NULL
            OR j.display_name ILIKE '%' || v_search || '%'
            OR j.email ILIKE '%' || v_search || '%'
        )
    )
    SELECT
        f.user_id,
        f.display_name,
        f.email,
        f.user_type,
        f.department_id,
        f.department_name,
        f.jurisdiction_id,
        f.jurisdiction_name,
        f.status,
        f.assignment_id,
        f.created_at,
        COUNT(*) OVER() AS total_count
    FROM filtered f
    ORDER BY f.created_at DESC, f.email ASC
    LIMIT v_limit
    OFFSET v_offset;
END;
$$;

REVOKE ALL ON FUNCTION app.admin_list_users_and_officers(text, text, uuid, uuid, text, int, int) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.admin_list_users_and_officers(text, text, uuid, uuid, text, int, int) FROM anon;
GRANT EXECUTE ON FUNCTION app.admin_list_users_and_officers(text, text, uuid, uuid, text, int, int) TO authenticated;

-- Appoint an existing user as an officer using app.provision_staff_assignment(...)
CREATE OR REPLACE FUNCTION app.admin_appoint_officer(
    p_user_id uuid,
    p_source_department_id text,
    p_jurisdiction_code text
)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_dept_id uuid;
    v_juris_id uuid;
BEGIN
    v_actor_id := app.current_actor_id();
    IF NOT app.admin_is_active() THEN
        RAISE EXCEPTION 'Active platform administrator access required.'
            USING ERRCODE = '42501';
    END IF;

    IF p_jurisdiction_code IS NULL OR btrim(p_jurisdiction_code) = '' THEN
        RAISE EXCEPTION 'Officer appointment requires a valid jurisdiction_code.'
            USING ERRCODE = '22023';
    END IF;

    SELECT id INTO v_dept_id
    FROM app.departments
    WHERE source_department_id = p_source_department_id;

    SELECT id INTO v_juris_id
    FROM app.jurisdictions
    WHERE jurisdiction_code = p_jurisdiction_code;

    IF v_dept_id IS NOT NULL AND v_juris_id IS NOT NULL AND EXISTS (
        SELECT 1
        FROM app.staff_assignments sa
        WHERE sa.user_id = p_user_id
          AND sa.department_id = v_dept_id
          AND sa.jurisdiction_id = v_juris_id
          AND sa.role = 'officer'
          AND sa.is_active = true
    ) THEN
        RAISE EXCEPTION 'User already has an active officer assignment for this department and jurisdiction.'
            USING ERRCODE = '23505';
    END IF;

    RETURN app.provision_staff_assignment(
        p_user_id,
        p_source_department_id,
        p_jurisdiction_code,
        'officer',
        v_actor_id
    );
END;
$$;

REVOKE ALL ON FUNCTION app.admin_appoint_officer(uuid, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.admin_appoint_officer(uuid, text, text) FROM anon;
GRANT EXECUTE ON FUNCTION app.admin_appoint_officer(uuid, text, text) TO authenticated;
