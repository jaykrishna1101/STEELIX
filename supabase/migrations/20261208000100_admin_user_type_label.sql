-- Migration: Label active platform administrators as 'Admin' in admin user directory RPC.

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
            CASE
                WHEN pa.user_id IS NOT NULL THEN 'Admin'
                WHEN o.assignment_id IS NOT NULL THEN 'Officer'
                ELSE 'Citizen'
            END AS user_type,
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
        LEFT JOIN app.platform_admins pa ON pa.user_id = u.id AND pa.is_active = true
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
            OR (p_user_type = 'admin' AND j.user_type = 'Admin')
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
