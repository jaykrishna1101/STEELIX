-- Phase E: Scheduled Department Splits, Routing Override Indexes, and Service Worker Grants

-- -----------------------------------------------------------------------------
-- 1. Allow SCHEDULED status for future-effective department split plans
-- -----------------------------------------------------------------------------
DO $$
DECLARE
    v_con_name text;
BEGIN
    SELECT c.conname
    INTO v_con_name
    FROM pg_constraint c
    WHERE c.conrelid = 'app.department_split_plans'::regclass
      AND c.contype = 'c'
      AND pg_get_constraintdef(c.oid) LIKE '%plan_status%';

    IF v_con_name IS NOT NULL THEN
        EXECUTE format(
            'ALTER TABLE app.department_split_plans DROP CONSTRAINT %I',
            v_con_name
        );
    END IF;
END $$;

ALTER TABLE app.department_split_plans
    ADD CONSTRAINT chk_department_split_plans_status
    CHECK (plan_status IN ('DRAFT', 'VALIDATED', 'SCHEDULED', 'APPLIED', 'FAILED', 'CANCELLED'));

CREATE INDEX IF NOT EXISTS idx_dept_split_plans_scheduled_due
    ON app.department_split_plans (effective_at ASC)
    WHERE plan_status = 'SCHEDULED';

-- -----------------------------------------------------------------------------
-- 2. Composite index for jurisdiction-scoped + category-wide routing overrides
-- -----------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_dept_routing_overrides_cat_jur_eff
    ON app.department_routing_overrides (category_id, jurisdiction_id, effective_from DESC)
    WHERE is_active = true;

-- -----------------------------------------------------------------------------
-- 3. Service worker table grants needed for scheduled split activation & work migration
-- -----------------------------------------------------------------------------
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'loksuno_service_worker') THEN
        GRANT SELECT, INSERT, UPDATE ON TABLE app.departments TO loksuno_service_worker;
        GRANT SELECT, INSERT, UPDATE ON TABLE app.department_split_plans TO loksuno_service_worker;
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE app.department_routing_overrides TO loksuno_service_worker;
        GRANT SELECT, INSERT, UPDATE ON TABLE app.department_agents TO loksuno_service_worker;
        GRANT SELECT, INSERT ON TABLE app.department_agent_revisions TO loksuno_service_worker;
        IF to_regclass('app.department_jurisdictions') IS NOT NULL THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE app.department_jurisdictions TO loksuno_service_worker;
        END IF;
        IF to_regclass('app.agent_capability_flags') IS NOT NULL THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE app.agent_capability_flags TO loksuno_service_worker;
        END IF;
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE app.agent_tool_grants TO loksuno_service_worker;
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE app.agent_connector_bindings TO loksuno_service_worker;
        GRANT SELECT, UPDATE ON TABLE app.grievances TO loksuno_service_worker;
        GRANT SELECT, INSERT, UPDATE ON TABLE app.grievance_assignments TO loksuno_service_worker;
        GRANT SELECT, INSERT, UPDATE ON TABLE app.department_ai_work_items TO loksuno_service_worker;
        GRANT SELECT, UPDATE ON TABLE app.department_ai_runs TO loksuno_service_worker;
        GRANT SELECT, UPDATE ON TABLE app.workflow_runs TO loksuno_service_worker;
        GRANT SELECT, UPDATE ON TABLE app.workflow_jobs TO loksuno_service_worker;
    END IF;
END $$;
