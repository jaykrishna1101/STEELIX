-- Proposal for DB Migration Steward (O3 Status Transition Engine)
-- Do NOT apply directly from Developer B workflow; review and fold into timestamped migration.

-- 1. Allow supervisors to apply authorized workflow transitions (including RESOLVED/CLOSED)
--    on non-sensitive grievances within their department and optional jurisdiction scope.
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
              AND sa.role = 'supervisor'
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
              AND sa.role = 'supervisor'
              AND sa.department_id = app.grievances.department_id
        )
    );

-- 2. Auto-increment app.grievances.version safely on canonical updates without broadening
--    column UPDATE grants unnecessarily.
CREATE OR REPLACE FUNCTION app.bump_grievance_version()
RETURNS trigger
LANGUAGE plpgsql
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
