-- =============================================================================
-- Fallback officer routing when a department has no dedicated officer + RLS alignment
-- =============================================================================
-- 1. Updates app.auto_assign_grievance_to_department_officer so grievances in
--    departments without a dedicated officer fall back to an active officer
--    (preferring matching jurisdiction and lowest active caseload).
-- 2. Updates grievances_officer_select and grievances_officer_update so an
--    active officer can always view and act on grievances explicitly assigned
--    to them (assigned_officer_id = app.current_actor_id()).
-- =============================================================================

CREATE OR REPLACE FUNCTION app.auto_assign_grievance_to_department_officer(
    p_grievance_id uuid
)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = app, public
AS $$
DECLARE
    v_actor_id uuid;
    v_grievance record;
    v_officer_id uuid;
BEGIN
    v_actor_id := app.current_actor_id();

    SELECT
        g.id,
        g.citizen_user_id,
        g.department_id,
        g.jurisdiction_id,
        g.assigned_officer_id,
        g.status
    INTO v_grievance
    FROM app.grievances g
    WHERE g.id = p_grievance_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RETURN NULL;
    END IF;

    IF v_grievance.citizen_user_id IS DISTINCT FROM v_actor_id
       AND current_user <> 'loksuno_service_worker' THEN
        RAISE EXCEPTION 'Not authorized to auto-assign grievance %', p_grievance_id
            USING ERRCODE = '42501';
    END IF;

    IF v_grievance.assigned_officer_id IS NOT NULL THEN
        RETURN v_grievance.assigned_officer_id;
    END IF;

    IF v_grievance.department_id IS NULL OR v_grievance.status <> 'SUBMITTED' THEN
        RETURN NULL;
    END IF;

    -- 1. Prefer an active officer in the grievance's own department
    SELECT sa.user_id
    INTO v_officer_id
    FROM app.staff_assignments sa
    WHERE sa.is_active = true
      AND sa.role = 'officer'
      AND sa.department_id = v_grievance.department_id
    ORDER BY
        CASE
            WHEN v_grievance.jurisdiction_id IS NOT NULL
                 AND sa.jurisdiction_id = v_grievance.jurisdiction_id THEN 0
            WHEN sa.jurisdiction_id IS NULL THEN 1
            ELSE 2
        END ASC,
        (
            SELECT COUNT(*)
            FROM app.grievances og
            WHERE og.assigned_officer_id = sa.user_id
              AND og.status NOT IN ('RESOLVED', 'CLOSED', 'REJECTED')
        ) ASC,
        sa.created_at ASC,
        sa.user_id ASC
    LIMIT 1;

    -- 2. Fallback: if that department has no active officer, assign to an active officer
    --    matching the grievance jurisdiction (or lowest active caseload) so it is not stranded.
    IF v_officer_id IS NULL THEN
        SELECT sa.user_id
        INTO v_officer_id
        FROM app.staff_assignments sa
        WHERE sa.is_active = true
          AND sa.role = 'officer'
        ORDER BY
            CASE
                WHEN v_grievance.jurisdiction_id IS NOT NULL
                     AND sa.jurisdiction_id = v_grievance.jurisdiction_id THEN 0
                WHEN sa.jurisdiction_id IS NULL THEN 1
                ELSE 2
            END ASC,
            (
                SELECT COUNT(*)
                FROM app.grievances og
                WHERE og.assigned_officer_id = sa.user_id
                  AND og.status NOT IN ('RESOLVED', 'CLOSED', 'REJECTED')
            ) ASC,
            sa.created_at ASC,
            sa.user_id ASC
        LIMIT 1;
    END IF;

    IF v_officer_id IS NULL THEN
        RETURN NULL;
    END IF;

    UPDATE app.grievances
    SET assigned_officer_id = v_officer_id,
        updated_at = now()
    WHERE id = p_grievance_id
      AND assigned_officer_id IS NULL;

    BEGIN
        INSERT INTO app.grievance_assignments (
            grievance_id,
            department_id,
            jurisdiction_id,
            assigned_officer_id,
            assigned_by_user_id,
            assignment_reason
        ) VALUES (
            p_grievance_id,
            v_grievance.department_id,
            v_grievance.jurisdiction_id,
            v_officer_id,
            NULL,
            'Automatic intake routing to department officer'
        );
    EXCEPTION
        WHEN undefined_table OR undefined_column THEN
            NULL;
    END;

    RETURN v_officer_id;
END;
$$;

DROP POLICY IF EXISTS grievances_officer_select ON app.grievances;
CREATE POLICY grievances_officer_select ON app.grievances
    FOR SELECT TO authenticated
    USING (
        app.grievances.department_id IS NOT NULL
        AND EXISTS (
            SELECT 1
            FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role = 'officer'
              AND (
                  app.grievances.assigned_officer_id = sa.user_id
                  OR (
                      sa.department_id IS NOT NULL
                      AND sa.department_id = app.grievances.department_id
                      AND app.grievances.is_sensitive = false
                      AND sa.jurisdiction_id IS NOT NULL
                      AND app.grievances.jurisdiction_id = sa.jurisdiction_id
                  )
              )
        )
    );

DROP POLICY IF EXISTS grievances_officer_update ON app.grievances;
CREATE POLICY grievances_officer_update ON app.grievances
    FOR UPDATE TO authenticated
    USING (
        app.grievances.department_id IS NOT NULL
        AND EXISTS (
            SELECT 1
            FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role = 'officer'
              AND (
                  app.grievances.assigned_officer_id = sa.user_id
                  OR (
                      sa.department_id IS NOT NULL
                      AND sa.department_id = app.grievances.department_id
                      AND app.grievances.is_sensitive = false
                      AND sa.jurisdiction_id IS NOT NULL
                      AND app.grievances.jurisdiction_id = sa.jurisdiction_id
                  )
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
              AND sa.role = 'officer'
              AND (
                  app.grievances.assigned_officer_id = sa.user_id
                  OR (
                      sa.department_id IS NOT NULL
                      AND sa.department_id = app.grievances.department_id
                  )
              )
        )
    );
