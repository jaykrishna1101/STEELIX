-- Migration: Staff Directory (O2) & Reconciled Supervisor Transitions/Decisions (O3 + O14)

-- 1. O2 Department staff directory projection scoped strictly to active staff members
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

-- Allow staff to close prior assignment effective_to windows during assignment handoff
GRANT UPDATE (effective_to) ON TABLE app.grievance_assignments TO authenticated;

-- 2. Reconciled O3 + O14 Supervisor & Admin Update Policy on app.grievances
-- Strictly scoped to non-sensitive grievances within department & optional jurisdiction scope.
DROP POLICY IF EXISTS grievances_supervisor_review_update ON app.grievances;
DROP POLICY IF EXISTS grievances_supervisor_update ON app.grievances;
CREATE POLICY grievances_supervisor_update ON app.grievances
    FOR UPDATE TO authenticated
    USING (
        app.grievances.department_id IS NOT NULL
        AND app.grievances.is_sensitive = false
        AND EXISTS (
            SELECT 1
            FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('supervisor', 'admin')
              AND sa.department_id IS NOT NULL
              AND sa.department_id = app.grievances.department_id
              AND (
                  sa.jurisdiction_id IS NULL
                  OR app.grievances.jurisdiction_id = sa.jurisdiction_id
              )
        )
    )
    WITH CHECK (
        app.grievances.department_id IS NOT NULL
        AND EXISTS (
            SELECT 1
            FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('supervisor', 'admin')
              AND sa.department_id = app.grievances.department_id
        )
    );

-- 3. Auto-increment app.grievances.version safely on canonical status/officer transitions
CREATE OR REPLACE FUNCTION app.bump_grievance_version()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    IF NEW.status IS DISTINCT FROM OLD.status
       OR NEW.assigned_officer_id IS DISTINCT FROM OLD.assigned_officer_id THEN
        NEW.version := OLD.version + 1;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_grievances_bump_version ON app.grievances;
CREATE TRIGGER trg_grievances_bump_version
    BEFORE UPDATE ON app.grievances
    FOR EACH ROW
    EXECUTE FUNCTION app.bump_grievance_version();
