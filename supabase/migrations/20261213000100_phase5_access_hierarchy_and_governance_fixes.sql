-- Phase 5A Security & Integrity Fixes (BL-07, BL-08)
-- UNAPPLIED LOCAL MIGRATION — requires owner review before applying to hosted Supabase.
-- Repairs:
-- 1. app.admin_provision_staff_role PROMOTE/DEMOTE stale-assignment cleanup, concurrency lock,
--    self-modification denial, and scoped REVOKE 404 semantics while preserving multi-dept roles.
-- 2. Platform admin alignment on staff_provisioning_audit, retention_holds, retention_execution_logs RLS.

-- =============================================================================
-- 1. Hardened Staff Provisioning RPC (BL-07)
-- =============================================================================
CREATE OR REPLACE FUNCTION app.admin_provision_staff_role(
    p_target_user_id uuid,
    p_department_id uuid,
    p_jurisdiction_id uuid,
    p_role text,
    p_action text
)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_dept_code text;
    v_juris_code text;
    v_assignment_id uuid;
    v_target_rank int;
    v_max_rank int;
    v_deactivated_count int := 0;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL OR (
        NOT app.admin_is_active()
        AND NOT EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = v_actor_id AND sa.is_active = true AND sa.role = 'admin'
        )
    ) THEN
        RAISE EXCEPTION 'Active system or platform administrator access required.'
            USING ERRCODE = '42501';
    END IF;

    IF p_target_user_id IS NULL THEN
        RAISE EXCEPTION 'target_user_id is required.' USING ERRCODE = '22023';
    END IF;

    IF p_target_user_id = v_actor_id THEN
        RAISE EXCEPTION 'Administrators cannot modify their own staff assignments or escalate their own privileges.'
            USING ERRCODE = '42501';
    END IF;

    IF p_action NOT IN ('ASSIGN', 'REVOKE', 'PROMOTE', 'DEMOTE') THEN
        RAISE EXCEPTION 'Invalid provisioning action: %', p_action USING ERRCODE = '22023';
    END IF;

    IF p_department_id IS NULL THEN
        RAISE EXCEPTION 'Staff role provisioning requires department_id.' USING ERRCODE = '22023';
    END IF;

    -- Serialize concurrent provisioning / promotion / demotion / revocation per user+department.
    PERFORM pg_advisory_xact_lock(
        hashtext(p_target_user_id::text || ':' || p_department_id::text)
    );

    IF p_action = 'REVOKE' THEN
        WITH revoked AS (
            UPDATE app.staff_assignments
            SET is_active = false,
                updated_at = now()
            WHERE user_id = p_target_user_id
              AND department_id = p_department_id
              AND is_active = true
              AND (p_jurisdiction_id IS NULL OR jurisdiction_id = p_jurisdiction_id)
            RETURNING id
        )
        SELECT id INTO v_assignment_id
        FROM revoked
        ORDER BY id ASC
        LIMIT 1;

        IF v_assignment_id IS NULL THEN
            RAISE EXCEPTION 'No active staff assignment found for target user in the specified scope.'
                USING ERRCODE = 'P0002';
        END IF;

        RETURN v_assignment_id;
    END IF;

    IF p_role NOT IN ('officer', 'supervisor', 'admin') THEN
        RAISE EXCEPTION 'Invalid staff role: %', p_role USING ERRCODE = '22023';
    END IF;
    IF p_role = 'officer' AND p_jurisdiction_id IS NULL THEN
        RAISE EXCEPTION 'Officer role assignment requires jurisdiction_id.' USING ERRCODE = '22023';
    END IF;

    SELECT source_department_id INTO v_dept_code
    FROM app.departments
    WHERE id = p_department_id;
    IF v_dept_code IS NULL THEN
        RAISE EXCEPTION 'Unknown department_id: %', p_department_id USING ERRCODE = '22023';
    END IF;

    IF p_jurisdiction_id IS NOT NULL THEN
        SELECT jurisdiction_code INTO v_juris_code
        FROM app.jurisdictions
        WHERE id = p_jurisdiction_id;
        IF v_juris_code IS NULL THEN
            RAISE EXCEPTION 'Unknown jurisdiction_id: %', p_jurisdiction_id USING ERRCODE = '22023';
        END IF;
    END IF;

    v_target_rank := CASE p_role
        WHEN 'officer' THEN 1
        WHEN 'supervisor' THEN 2
        WHEN 'admin' THEN 3
        ELSE 0
    END;

    -- Lock existing active assignments in this target department only (preserves other departments).
    PERFORM 1
    FROM app.staff_assignments sa
    WHERE sa.user_id = p_target_user_id
      AND sa.department_id = p_department_id
      AND sa.is_active = true
    FOR UPDATE;

    SELECT COALESCE(MAX(
        CASE sa.role
            WHEN 'officer' THEN 1
            WHEN 'supervisor' THEN 2
            WHEN 'admin' THEN 3
            ELSE 0
        END
    ), 0) INTO v_max_rank
    FROM app.staff_assignments sa
    WHERE sa.user_id = p_target_user_id
      AND sa.department_id = p_department_id
      AND sa.is_active = true;

    IF p_action = 'PROMOTE' THEN
        IF v_max_rank = 0 OR v_max_rank >= v_target_rank THEN
            RAISE EXCEPTION 'PROMOTE requires an existing active lower-tier assignment in the target department.'
                USING ERRCODE = '22023';
        END IF;

        -- Deactivate obsolete lower-tier roles within THIS department only so elevated scope replaces stale officer rows.
        UPDATE app.staff_assignments
        SET is_active = false,
            updated_at = now()
        WHERE user_id = p_target_user_id
          AND department_id = p_department_id
          AND is_active = true
          AND (
              CASE role
                  WHEN 'officer' THEN 1
                  WHEN 'supervisor' THEN 2
                  WHEN 'admin' THEN 3
                  ELSE 0
              END
          ) < v_target_rank;

    ELSIF p_action = 'DEMOTE' THEN
        IF v_max_rank <= v_target_rank THEN
            RAISE EXCEPTION 'DEMOTE requires an existing active higher-tier assignment in the target department.'
                USING ERRCODE = '22023';
        END IF;

        -- Deactivate ALL higher-tier active assignments in THIS department so elevated privileges cannot linger.
        UPDATE app.staff_assignments
        SET is_active = false,
            updated_at = now()
        WHERE user_id = p_target_user_id
          AND department_id = p_department_id
          AND is_active = true
          AND (
              CASE role
                  WHEN 'officer' THEN 1
                  WHEN 'supervisor' THEN 2
                  WHEN 'admin' THEN 3
                  ELSE 0
              END
          ) > v_target_rank;
        GET DIAGNOSTICS v_deactivated_count = ROW_COUNT;

        -- If target role already exists and is active in exact scope after deactivating higher roles, return it.
        SELECT sa.id INTO v_assignment_id
        FROM app.staff_assignments sa
        WHERE sa.user_id = p_target_user_id
          AND sa.department_id = p_department_id
          AND sa.role = p_role
          AND sa.is_active = true
          AND sa.jurisdiction_id IS NOT DISTINCT FROM p_jurisdiction_id
        LIMIT 1;
        IF v_assignment_id IS NOT NULL THEN
            RETURN v_assignment_id;
        END IF;
    END IF;

    RETURN app.provision_staff_assignment(
        p_target_user_id,
        v_dept_code,
        v_juris_code,
        p_role,
        v_actor_id
    );
END;
$$;

REVOKE ALL ON FUNCTION app.admin_provision_staff_role(uuid, uuid, uuid, text, text) FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        EXECUTE 'REVOKE ALL ON FUNCTION app.admin_provision_staff_role(uuid, uuid, uuid, text, text) FROM anon';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        EXECUTE 'GRANT EXECUTE ON FUNCTION app.admin_provision_staff_role(uuid, uuid, uuid, text, text) TO authenticated';
    END IF;
END
$$;
GRANT EXECUTE ON FUNCTION app.admin_provision_staff_role(uuid, uuid, uuid, text, text) TO loksuno_service_worker;

-- =============================================================================
-- 2. Align Provisioning & Retention RLS with app.platform_admins (BL-07, BL-08)
-- =============================================================================
DROP POLICY IF EXISTS staff_provisioning_admin ON app.staff_provisioning_audit;
CREATE POLICY staff_provisioning_admin ON app.staff_provisioning_audit
    FOR ALL TO authenticated
    USING (
        app.is_platform_admin(app.current_actor_id())
        OR EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role = 'admin'
        )
    )
    WITH CHECK (
        admin_user_id = app.current_actor_id()
        AND (
            app.is_platform_admin(app.current_actor_id())
            OR EXISTS (
                SELECT 1 FROM app.staff_assignments sa
                WHERE sa.user_id = app.current_actor_id()
                  AND sa.is_active = true
                  AND sa.role = 'admin'
            )
        )
    );

DROP POLICY IF EXISTS retention_holds_staff ON app.retention_holds;
CREATE POLICY retention_holds_staff ON app.retention_holds
    FOR ALL TO authenticated
    USING (
        app.is_platform_admin(app.current_actor_id())
        OR EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('supervisor', 'admin')
        )
    )
    WITH CHECK (
        app.is_platform_admin(app.current_actor_id())
        OR EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('supervisor', 'admin')
        )
    );

DROP POLICY IF EXISTS retention_execution_logs_staff ON app.retention_execution_logs;
CREATE POLICY retention_execution_logs_staff ON app.retention_execution_logs
    FOR ALL TO authenticated
    USING (
        app.is_platform_admin(app.current_actor_id())
        OR EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('supervisor', 'admin')
        )
    )
    WITH CHECK (
        executed_by = app.current_actor_id()
        AND (
            app.is_platform_admin(app.current_actor_id())
            OR EXISTS (
                SELECT 1 FROM app.staff_assignments sa
                WHERE sa.user_id = app.current_actor_id()
                  AND sa.is_active = true
                  AND sa.role IN ('supervisor', 'admin')
            )
        )
    );
