-- Proposal for DB Migration Steward (O2 Assignment Foundation)
-- Do NOT apply directly from Developer B workflow; review and fold into timestamped migration.

-- 1. Department staff directory projection scoped strictly to active staff members.
CREATE OR REPLACE FUNCTION app.list_department_staff(
    p_department_id uuid,
    p_jurisdiction_id uuid DEFAULT NULL
)
RETURNS TABLE (
    user_id uuid,
    display_name text,
    role text,
    department_id uuid,
    jurisdiction_id uuid,
    jurisdiction_name text
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = app, public
AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM app.staff_assignments caller
        WHERE caller.user_id = app.current_actor_id()
          AND caller.is_active = true
          AND caller.role IN ('officer', 'supervisor', 'admin')
    ) THEN
        RAISE EXCEPTION 'Unauthorized staff directory lookup' USING ERRCODE = '42501';
    END IF;

    RETURN QUERY
    SELECT
        sa.user_id,
        COALESCE(up.display_name, sa.user_id::text) AS display_name,
        sa.role,
        sa.department_id,
        sa.jurisdiction_id,
        j.name AS jurisdiction_name
    FROM app.staff_assignments sa
    LEFT JOIN app.user_profiles up ON up.id = sa.user_id
    LEFT JOIN app.jurisdictions j ON j.id = sa.jurisdiction_id
    WHERE sa.is_active = true
      AND sa.department_id = p_department_id
      AND (
          p_jurisdiction_id IS NULL
          OR sa.jurisdiction_id IS NULL
          OR sa.jurisdiction_id = p_jurisdiction_id
      )
    ORDER BY sa.role DESC, display_name ASC;
END;
$$;

REVOKE ALL ON FUNCTION app.list_department_staff(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.list_department_staff(uuid, uuid) TO authenticated;

-- 2. Allow staff to close prior assignment effective_to windows during assignment handoff.
GRANT UPDATE (effective_to) ON app.grievance_assignments TO authenticated;
