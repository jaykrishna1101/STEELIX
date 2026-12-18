-- Phase 7: Operational Controls, Dead-Letter Visibility, Department Addition, and Reviewed Department Splits

-- -----------------------------------------------------------------------------
-- 1. Department Lifecycle Metadata (Preserves all historical attribution)
-- -----------------------------------------------------------------------------
ALTER TABLE app.departments
    ADD COLUMN IF NOT EXISTS is_active boolean NOT NULL DEFAULT true,
    ADD COLUMN IF NOT EXISTS lifecycle_status text NOT NULL DEFAULT 'active' CHECK (
        lifecycle_status IN ('active', 'splitting', 'retired')
    ),
    ADD COLUMN IF NOT EXISTS retired_at timestamptz NULL,
    ADD COLUMN IF NOT EXISTS superseded_by_department_ids uuid[] NOT NULL DEFAULT ARRAY[]::uuid[];

-- -----------------------------------------------------------------------------
-- 2. Audited Department Split Plans (Preview, Conflicts, Decisions & Idempotency)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app.department_split_plans (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_department_id uuid NOT NULL REFERENCES app.departments(id) ON DELETE RESTRICT,
    effective_at timestamptz NOT NULL,
    plan_status text NOT NULL DEFAULT 'DRAFT' CHECK (
        plan_status IN ('DRAFT', 'VALIDATED', 'APPLIED', 'FAILED', 'CANCELLED')
    ),
    successor_specs jsonb NOT NULL DEFAULT '[]'::jsonb,
    category_routing_rules jsonb NOT NULL DEFAULT '[]'::jsonb,
    work_migration_decisions jsonb NOT NULL DEFAULT '[]'::jsonb,
    open_work_inventory jsonb NOT NULL DEFAULT '{}'::jsonb,
    conflicts jsonb NOT NULL DEFAULT '[]'::jsonb,
    applied_summary jsonb NULL,
    plan_version integer NOT NULL DEFAULT 1 CHECK (plan_version >= 1),
    idempotency_key text NULL UNIQUE,
    created_by_user_id uuid NULL REFERENCES auth.users(id) ON DELETE SET NULL,
    applied_by_user_id uuid NULL REFERENCES auth.users(id) ON DELETE SET NULL,
    applied_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_dept_split_plans_source_status
    ON app.department_split_plans (source_department_id, plan_status, created_at DESC);

DROP TRIGGER IF EXISTS trg_department_split_plans_touch ON app.department_split_plans;
CREATE TRIGGER trg_department_split_plans_touch
    BEFORE UPDATE ON app.department_split_plans
    FOR EACH ROW
    EXECUTE FUNCTION app.touch_department_ai_updated_at();

-- -----------------------------------------------------------------------------
-- 3. Effective-Dated Successor Routing Overrides (Routes NEW cases starting effective_from)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app.department_routing_overrides (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    split_plan_id uuid NOT NULL REFERENCES app.department_split_plans(id) ON DELETE CASCADE,
    source_department_id uuid NOT NULL REFERENCES app.departments(id) ON DELETE RESTRICT,
    category_id text NOT NULL REFERENCES app.category_master(category_id),
    jurisdiction_id uuid NULL REFERENCES app.jurisdictions(id) ON DELETE SET NULL,
    target_department_id uuid NOT NULL REFERENCES app.departments(id) ON DELETE RESTRICT,
    effective_from timestamptz NOT NULL,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_dept_routing_overrides_lookup
    ON app.department_routing_overrides (category_id, effective_from DESC)
    WHERE is_active = true;

-- -----------------------------------------------------------------------------
-- 4. RLS Policies for Split Plans & Routing Overrides
-- -----------------------------------------------------------------------------
REVOKE ALL ON TABLE app.department_split_plans FROM PUBLIC, anon;
REVOKE ALL ON TABLE app.department_routing_overrides FROM PUBLIC, anon;

GRANT SELECT ON TABLE app.department_split_plans TO authenticated;
GRANT SELECT ON TABLE app.department_routing_overrides TO authenticated;

ALTER TABLE app.department_split_plans ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_split_plans FORCE ROW LEVEL SECURITY;
ALTER TABLE app.department_routing_overrides ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_routing_overrides FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS dept_split_plans_admin_select ON app.department_split_plans;
CREATE POLICY dept_split_plans_admin_select ON app.department_split_plans
    FOR SELECT TO authenticated
    USING (app.is_platform_admin(app.current_actor_id()));

DROP POLICY IF EXISTS dept_routing_overrides_staff_select ON app.department_routing_overrides;
CREATE POLICY dept_routing_overrides_staff_select ON app.department_routing_overrides
    FOR SELECT TO authenticated
    USING (true);
