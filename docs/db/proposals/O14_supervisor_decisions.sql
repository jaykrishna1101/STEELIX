-- Proposal for DB Migration Steward (O14 Supervisor Review Queue & Decision Controls)
-- Do NOT apply directly from Developer B workflow; review and fold into timestamped migration.

-- 1. Enable supervisor & admin updates on non-sensitive grievances within scope
--    so review decisions (APPROVE_RESOLUTION, RETURN_TO_OFFICER, CLOSE_CASE) persist via RLS.
CREATE POLICY grievances_supervisor_review_update ON app.grievances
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
              AND (sa.department_id IS NULL OR sa.department_id = app.grievances.department_id)
              AND (sa.jurisdiction_id IS NULL OR sa.jurisdiction_id = app.grievances.jurisdiction_id)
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
              AND (sa.department_id IS NULL OR sa.department_id = app.grievances.department_id)
        )
    );
