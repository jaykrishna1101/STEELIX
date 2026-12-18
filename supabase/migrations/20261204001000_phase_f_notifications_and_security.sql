-- Phase F: Scoped Notification Outbox RLS, Role-Separated Suppression Governance

-- -----------------------------------------------------------------------------
-- 1. Add department & grievance ownership columns to notification_outbox
-- -----------------------------------------------------------------------------
ALTER TABLE app.notification_outbox
    ADD COLUMN IF NOT EXISTS department_id uuid NULL REFERENCES app.departments(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS grievance_id uuid NULL REFERENCES app.grievances(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS created_by_user_id uuid NULL REFERENCES auth.users(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_notification_outbox_dept_created
    ON app.notification_outbox (department_id, created_at DESC);

CREATE OR REPLACE FUNCTION app.trg_notification_outbox_scope()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = app, pg_temp
AS $$
DECLARE
    v_actor uuid;
    v_dept uuid;
BEGIN
    v_actor := app.current_actor_id();
    IF NEW.created_by_user_id IS NULL THEN
        NEW.created_by_user_id := v_actor;
    END IF;

    IF NEW.department_id IS NULL AND NEW.grievance_id IS NOT NULL THEN
        SELECT g.department_id INTO v_dept
        FROM app.grievances g
        WHERE g.id = NEW.grievance_id;
        NEW.department_id := v_dept;
    END IF;

    IF NEW.department_id IS NULL AND v_actor IS NOT NULL THEN
        SELECT sa.department_id INTO v_dept
        FROM app.staff_assignments sa
        WHERE sa.user_id = v_actor AND sa.is_active = true
        ORDER BY sa.created_at ASC
        LIMIT 1;
        NEW.department_id := v_dept;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_notification_outbox_scope ON app.notification_outbox;
CREATE TRIGGER trg_notification_outbox_scope
    BEFORE INSERT ON app.notification_outbox
    FOR EACH ROW
    EXECUTE FUNCTION app.trg_notification_outbox_scope();

-- -----------------------------------------------------------------------------
-- 2. Replace global notification_outbox RLS with department-scoped + admin RLS
-- -----------------------------------------------------------------------------
DROP POLICY IF EXISTS notification_outbox_staff ON app.notification_outbox;
CREATE POLICY notification_outbox_department_scoped ON app.notification_outbox
    FOR ALL TO authenticated
    USING (
        app.is_platform_admin(app.current_actor_id())
        OR (
            department_id IS NOT NULL
            AND EXISTS (
                SELECT 1
                FROM app.staff_assignments sa
                WHERE sa.user_id = app.current_actor_id()
                  AND sa.is_active = true
                  AND sa.department_id = app.notification_outbox.department_id
            )
        )
    )
    WITH CHECK (
        app.is_platform_admin(app.current_actor_id())
        OR (
            department_id IS NOT NULL
            AND EXISTS (
                SELECT 1
                FROM app.staff_assignments sa
                WHERE sa.user_id = app.current_actor_id()
                  AND sa.is_active = true
                  AND sa.department_id = app.notification_outbox.department_id
            )
        )
    );

-- -----------------------------------------------------------------------------
-- 3. Restrict global suppression mutations to admins/supervisors (staff keep read)
-- -----------------------------------------------------------------------------
DROP POLICY IF EXISTS notification_suppression_staff ON app.notification_suppressions;
CREATE POLICY notification_suppression_staff_select ON app.notification_suppressions
    FOR SELECT TO authenticated
    USING (
        app.is_platform_admin(app.current_actor_id())
        OR EXISTS (
            SELECT 1
            FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
        )
    );

CREATE POLICY notification_suppression_privileged_write ON app.notification_suppressions
    FOR INSERT TO authenticated
    WITH CHECK (
        app.is_platform_admin(app.current_actor_id())
        OR EXISTS (
            SELECT 1
            FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('supervisor', 'admin')
        )
    );
