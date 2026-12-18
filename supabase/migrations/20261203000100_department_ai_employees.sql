-- Phase 1: Configurable Department AI Employees, Reusable Templates, Tool Grants,
-- Non-Secret Connector References, Immutable Published Revisions, and Scoped Access

CREATE OR REPLACE FUNCTION app.admin_is_active(p_user_id uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT p_user_id IS NOT NULL AND EXISTS (
        SELECT 1
        FROM app.platform_admins pa
        WHERE pa.user_id = p_user_id
          AND pa.is_active = true
    );
$$;

REVOKE ALL ON FUNCTION app.admin_is_active(uuid) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.admin_is_active(uuid) TO authenticated;

CREATE OR REPLACE FUNCTION app.is_platform_admin(p_user_id uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT app.admin_is_active(p_user_id);
$$;

REVOKE ALL ON FUNCTION app.is_platform_admin(uuid) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.is_platform_admin(uuid) TO authenticated;

CREATE TABLE IF NOT EXISTS app.agent_templates (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    template_key text NOT NULL UNIQUE CHECK (template_key ~ '^[a-z0-9][a-z0-9_-]{1,62}$'),
    display_name text NOT NULL CHECK (length(trim(display_name)) BETWEEN 1 AND 100 AND display_name !~ E'[\\r\\n]'),
    description text NOT NULL DEFAULT '' CHECK (length(description) <= 1000),
    category_scope text[] NOT NULL DEFAULT '{}'::text[],
    is_active boolean NOT NULL DEFAULT true,
    created_by uuid REFERENCES auth.users(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.agent_template_versions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    template_id uuid NOT NULL REFERENCES app.agent_templates(id) ON DELETE CASCADE,
    version_number integer NOT NULL CHECK (version_number >= 1),
    default_purpose text NOT NULL DEFAULT '' CHECK (length(default_purpose) <= 1000),
    default_instructions text NOT NULL DEFAULT '' CHECK (length(default_instructions) <= 24576),
    default_provider text NOT NULL DEFAULT 'google_gemini'
        CHECK (default_provider IN ('google_gemini', 'openai_compatible', 'anthropic', 'local_vllm')),
    default_model text NOT NULL CHECK (length(trim(default_model)) BETWEEN 1 AND 120),
    default_capabilities text[] NOT NULL DEFAULT '{}'::text[],
    default_tool_grants jsonb NOT NULL DEFAULT '[]'::jsonb,
    default_operational_limits jsonb NOT NULL DEFAULT '{}'::jsonb,
    default_escalation_policy jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (
            NOT COALESCE((default_escalation_policy->>'allow_auto_close_sensitive')::boolean, false)
            AND NOT COALESCE((default_escalation_policy->>'allow_auto_reject')::boolean, false)
            AND NOT COALESCE((default_escalation_policy->>'bypass_human_review_on_sensitive')::boolean, false)
        ),
    content_sha256 text NOT NULL CHECK (length(content_sha256) = 64),
    created_by uuid REFERENCES auth.users(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (template_id, version_number)
);

CREATE TABLE IF NOT EXISTS app.department_agents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    department_id uuid NOT NULL UNIQUE REFERENCES app.departments(id) ON DELETE RESTRICT,
    template_id uuid REFERENCES app.agent_templates(id) ON DELETE SET NULL,
    template_version_id uuid REFERENCES app.agent_template_versions(id) ON DELETE SET NULL,
    employee_name text NOT NULL CHECK (length(trim(employee_name)) BETWEEN 1 AND 100 AND employee_name !~ E'[\\r\\n]'),
    purpose text NOT NULL CHECK (length(trim(purpose)) BETWEEN 1 AND 1000),
    instructions text NOT NULL DEFAULT '' CHECK (length(instructions) <= 24576),
    model_provider text NOT NULL
        CHECK (model_provider IN ('google_gemini', 'openai_compatible', 'anthropic', 'local_vllm')),
    model_name text NOT NULL CHECK (length(trim(model_name)) BETWEEN 1 AND 120),
    temperature numeric(3,2) NOT NULL DEFAULT 0.20 CHECK (temperature >= 0.0 AND temperature <= 1.0),
    scope_mode text NOT NULL DEFAULT 'department_all'
        CHECK (scope_mode IN ('department_all', 'selected_jurisdictions')),
    jurisdiction_ids uuid[] NOT NULL DEFAULT '{}'::uuid[],
    enabled_capabilities text[] NOT NULL DEFAULT '{}'::text[],
    operational_limits jsonb NOT NULL DEFAULT '{}'::jsonb,
    escalation_policy jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (
            NOT COALESCE((escalation_policy->>'allow_auto_close_sensitive')::boolean, false)
            AND NOT COALESCE((escalation_policy->>'allow_auto_reject')::boolean, false)
            AND NOT COALESCE((escalation_policy->>'bypass_human_review_on_sensitive')::boolean, false)
        ),
    status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'active', 'paused')),
    draft_version integer NOT NULL DEFAULT 1 CHECK (draft_version >= 1),
    active_published_revision_id uuid NULL,
    updated_by uuid REFERENCES auth.users(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (
        (scope_mode = 'department_all' AND cardinality(jurisdiction_ids) = 0)
        OR (scope_mode = 'selected_jurisdictions' AND cardinality(jurisdiction_ids) >= 1)
    )
);

CREATE TABLE IF NOT EXISTS app.department_agent_revisions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    department_agent_id uuid NOT NULL REFERENCES app.department_agents(id) ON DELETE CASCADE,
    department_id uuid NOT NULL REFERENCES app.departments(id) ON DELETE RESTRICT,
    revision_number integer NOT NULL CHECK (revision_number >= 1),
    source_draft_version integer NOT NULL DEFAULT 1 CHECK (source_draft_version >= 1),
    config_snapshot jsonb NOT NULL,
    content_sha256 text NOT NULL CHECK (length(content_sha256) = 64),
    publish_note text NOT NULL DEFAULT '' CHECK (length(publish_note) <= 500),
    published_by uuid NOT NULL REFERENCES auth.users(id) ON DELETE RESTRICT,
    published_by_email text,
    published_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (department_agent_id, revision_number)
);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'fk_department_agents_active_published_revision'
          AND conrelid = 'app.department_agents'::regclass
    ) THEN
        ALTER TABLE app.department_agents
            ADD CONSTRAINT fk_department_agents_active_published_revision
            FOREIGN KEY (active_published_revision_id)
            REFERENCES app.department_agent_revisions(id)
            ON DELETE RESTRICT;
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS app.agent_tool_grants (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    department_agent_id uuid NOT NULL REFERENCES app.department_agents(id) ON DELETE CASCADE,
    tool_name text NOT NULL CHECK (length(trim(tool_name)) BETWEEN 1 AND 120),
    permission_mode text NOT NULL CHECK (permission_mode IN ('allow', 'require_approval', 'deny')),
    scope_patterns text[] NOT NULL DEFAULT '{}'::text[],
    constraints jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (department_agent_id, tool_name)
);

CREATE TABLE IF NOT EXISTS app.agent_connector_bindings (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    department_agent_id uuid NOT NULL REFERENCES app.department_agents(id) ON DELETE CASCADE,
    connector_key text NOT NULL CHECK (connector_key ~ '^[a-z0-9][a-z0-9_-]{1,78}$'),
    connector_type text NOT NULL CHECK (connector_type IN ('mcp', 'gmail', 'webhook', 'knowledge_base', 'database')),
    display_name text NOT NULL CHECK (length(trim(display_name)) BETWEEN 1 AND 120 AND display_name !~ E'[\\r\\n]'),
    endpoint_ref text NOT NULL DEFAULT '' CHECK (length(endpoint_ref) <= 256),
    secret_ref text NULL CHECK (
        secret_ref IS NULL
        OR secret_ref ~ '^(secret-ref|vault|env):[A-Za-z0-9._:/-]+$'
    ),
    scopes text[] NOT NULL DEFAULT '{}'::text[],
    is_enabled boolean NOT NULL DEFAULT true,
    verification_status text NOT NULL DEFAULT 'unverified'
        CHECK (verification_status IN ('unverified', 'verified', 'failed', 'unavailable')),
    last_health_check_at timestamptz NULL,
    last_health_detail text NULL CHECK (last_health_detail IS NULL OR length(last_health_detail) <= 500),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (department_agent_id, connector_key)
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_agent_template_versions_template_ver
    ON app.agent_template_versions (template_id, version_number DESC);
CREATE INDEX IF NOT EXISTS idx_department_agents_department
    ON app.department_agents (department_id);
CREATE INDEX IF NOT EXISTS idx_department_agents_active_rev
    ON app.department_agents (active_published_revision_id)
    WHERE active_published_revision_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_department_agent_revisions_agent_rev
    ON app.department_agent_revisions (department_agent_id, revision_number DESC);
CREATE INDEX IF NOT EXISTS idx_department_agent_revisions_dept
    ON app.department_agent_revisions (department_id, published_at DESC);
CREATE INDEX IF NOT EXISTS idx_agent_tool_grants_agent
    ON app.agent_tool_grants (department_agent_id);
CREATE INDEX IF NOT EXISTS idx_agent_connector_bindings_agent
    ON app.agent_connector_bindings (department_agent_id);

-- Immutability trigger for published AI employee revisions & template versions
CREATE OR REPLACE FUNCTION app.prevent_immutable_ai_revision_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    RAISE EXCEPTION '% is immutable and append-only; % is prohibited.', TG_TABLE_NAME, TG_OP
        USING ERRCODE = '42501';
END;
$$;

REVOKE ALL ON FUNCTION app.prevent_immutable_ai_revision_mutation() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.prevent_immutable_ai_revision_mutation() FROM anon;
REVOKE ALL ON FUNCTION app.prevent_immutable_ai_revision_mutation() FROM authenticated;

DROP TRIGGER IF EXISTS trg_agent_template_versions_immutable ON app.agent_template_versions;
CREATE TRIGGER trg_agent_template_versions_immutable
    BEFORE UPDATE OR DELETE ON app.agent_template_versions
    FOR EACH ROW
    EXECUTE FUNCTION app.prevent_immutable_ai_revision_mutation();

DROP TRIGGER IF EXISTS trg_department_agent_revisions_immutable ON app.department_agent_revisions;
CREATE TRIGGER trg_department_agent_revisions_immutable
    BEFORE UPDATE OR DELETE ON app.department_agent_revisions
    FOR EACH ROW
    EXECUTE FUNCTION app.prevent_immutable_ai_revision_mutation();

-- Touch updated_at helper trigger for mutable tables
CREATE OR REPLACE FUNCTION app.touch_department_ai_updated_at()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_agent_templates_touch ON app.agent_templates;
CREATE TRIGGER trg_agent_templates_touch
    BEFORE UPDATE ON app.agent_templates
    FOR EACH ROW
    EXECUTE FUNCTION app.touch_department_ai_updated_at();

DROP TRIGGER IF EXISTS trg_department_agents_touch ON app.department_agents;
CREATE TRIGGER trg_department_agents_touch
    BEFORE UPDATE ON app.department_agents
    FOR EACH ROW
    EXECUTE FUNCTION app.touch_department_ai_updated_at();

DROP TRIGGER IF EXISTS trg_agent_tool_grants_touch ON app.agent_tool_grants;
CREATE TRIGGER trg_agent_tool_grants_touch
    BEFORE UPDATE ON app.agent_tool_grants
    FOR EACH ROW
    EXECUTE FUNCTION app.touch_department_ai_updated_at();

DROP TRIGGER IF EXISTS trg_agent_connector_bindings_touch ON app.agent_connector_bindings;
CREATE TRIGGER trg_agent_connector_bindings_touch
    BEFORE UPDATE ON app.agent_connector_bindings
    FOR EACH ROW
    EXECUTE FUNCTION app.touch_department_ai_updated_at();

-- Grants (strictly revoke anon/public; RLS governs authenticated access)
REVOKE ALL ON TABLE app.agent_templates FROM PUBLIC, anon;
REVOKE ALL ON TABLE app.agent_template_versions FROM PUBLIC, anon;
REVOKE ALL ON TABLE app.department_agents FROM PUBLIC, anon;
REVOKE ALL ON TABLE app.department_agent_revisions FROM PUBLIC, anon;
REVOKE ALL ON TABLE app.agent_tool_grants FROM PUBLIC, anon;
REVOKE ALL ON TABLE app.agent_connector_bindings FROM PUBLIC, anon;

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE app.agent_templates TO authenticated;
GRANT SELECT, INSERT ON TABLE app.agent_template_versions TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE app.department_agents TO authenticated;
GRANT SELECT, INSERT ON TABLE app.department_agent_revisions TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE app.agent_tool_grants TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE app.agent_connector_bindings TO authenticated;

-- Enable & force RLS
ALTER TABLE app.agent_templates ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.agent_templates FORCE ROW LEVEL SECURITY;
ALTER TABLE app.agent_template_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.agent_template_versions FORCE ROW LEVEL SECURITY;
ALTER TABLE app.department_agents ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_agents FORCE ROW LEVEL SECURITY;
ALTER TABLE app.department_agent_revisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_agent_revisions FORCE ROW LEVEL SECURITY;
ALTER TABLE app.agent_tool_grants ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.agent_tool_grants FORCE ROW LEVEL SECURITY;
ALTER TABLE app.agent_connector_bindings ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.agent_connector_bindings FORCE ROW LEVEL SECURITY;

-- Platform admin full management policies
DROP POLICY IF EXISTS agent_templates_admin_all ON app.agent_templates;
CREATE POLICY agent_templates_admin_all ON app.agent_templates
    FOR ALL TO authenticated
    USING (app.admin_is_active(app.current_actor_id()))
    WITH CHECK (app.admin_is_active(app.current_actor_id()));

DROP POLICY IF EXISTS agent_template_versions_admin_select ON app.agent_template_versions;
CREATE POLICY agent_template_versions_admin_select ON app.agent_template_versions
    FOR SELECT TO authenticated
    USING (app.admin_is_active(app.current_actor_id()));

DROP POLICY IF EXISTS agent_template_versions_admin_insert ON app.agent_template_versions;
CREATE POLICY agent_template_versions_admin_insert ON app.agent_template_versions
    FOR INSERT TO authenticated
    WITH CHECK (app.admin_is_active(app.current_actor_id()));

DROP POLICY IF EXISTS department_agents_admin_all ON app.department_agents;
CREATE POLICY department_agents_admin_all ON app.department_agents
    FOR ALL TO authenticated
    USING (app.admin_is_active(app.current_actor_id()))
    WITH CHECK (app.admin_is_active(app.current_actor_id()));

DROP POLICY IF EXISTS agent_tool_grants_admin_all ON app.agent_tool_grants;
CREATE POLICY agent_tool_grants_admin_all ON app.agent_tool_grants
    FOR ALL TO authenticated
    USING (app.admin_is_active(app.current_actor_id()))
    WITH CHECK (app.admin_is_active(app.current_actor_id()));

DROP POLICY IF EXISTS agent_connector_bindings_admin_all ON app.agent_connector_bindings;
CREATE POLICY agent_connector_bindings_admin_all ON app.agent_connector_bindings
    FOR ALL TO authenticated
    USING (app.admin_is_active(app.current_actor_id()))
    WITH CHECK (app.admin_is_active(app.current_actor_id()));

DROP POLICY IF EXISTS department_agent_revisions_admin_select ON app.department_agent_revisions;
CREATE POLICY department_agent_revisions_admin_select ON app.department_agent_revisions
    FOR SELECT TO authenticated
    USING (app.admin_is_active(app.current_actor_id()));

DROP POLICY IF EXISTS department_agent_revisions_admin_insert ON app.department_agent_revisions;
CREATE POLICY department_agent_revisions_admin_insert ON app.department_agent_revisions
    FOR INSERT TO authenticated
    WITH CHECK (app.admin_is_active(app.current_actor_id()));

-- Direct table access to app.department_agents and app.department_agent_revisions
-- remains strictly restricted to active platform administrators so unpublished drafts,
-- raw instructions, internal endpoint/secret refs, and publisher metadata cannot be
-- queried directly by department staff.
DROP POLICY IF EXISTS department_agents_staff_select_published_ptr ON app.department_agents;
DROP POLICY IF EXISTS department_agent_revisions_staff_select ON app.department_agent_revisions;
DROP FUNCTION IF EXISTS app.is_active_published_department_revision(uuid);

-- Sanitized, server-authorized staff capability projection for active officers/supervisors.
CREATE OR REPLACE FUNCTION app.get_department_published_capabilities(
    p_department_id uuid DEFAULT NULL
)
RETURNS TABLE (
    department_id uuid,
    department_name text,
    source_department_id text,
    published boolean,
    employee_name text,
    purpose text,
    model_provider text,
    model_name text,
    scope_mode text,
    resolved_jurisdictions jsonb,
    enabled_capabilities text[],
    tool_grants jsonb,
    configured_connections jsonb,
    approval_requirements jsonb,
    published_revision_id uuid,
    published_revision_number integer,
    published_at timestamptz
)
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required.'
            USING ERRCODE = '42501';
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM app.staff_assignments sa
        WHERE sa.user_id = v_actor_id
          AND sa.is_active = true
          AND sa.role IN ('officer', 'supervisor', 'admin')
          AND sa.department_id IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'Active department staff assignment is required.'
            USING ERRCODE = '42501';
    END IF;

    IF p_department_id IS NOT NULL AND NOT EXISTS (
        SELECT 1
        FROM app.staff_assignments sa
        WHERE sa.user_id = v_actor_id
          AND sa.is_active = true
          AND sa.role IN ('officer', 'supervisor', 'admin')
          AND sa.department_id = p_department_id
    ) THEN
        RAISE EXCEPTION 'Access denied: caller does not hold an active assignment in requested department.'
            USING ERRCODE = '42501';
    END IF;

    IF p_department_id IS NOT NULL AND EXISTS (
        SELECT 1
        FROM app.department_agents da
        JOIN app.department_agent_revisions r
          ON r.id = da.active_published_revision_id
        WHERE da.department_id = p_department_id
          AND COALESCE(r.config_snapshot->>'scope_mode', 'department_all') = 'selected_jurisdictions'
          AND NOT EXISTS (
              SELECT 1
              FROM app.staff_assignments sa
              WHERE sa.user_id = v_actor_id
                AND sa.is_active = true
                AND sa.role IN ('officer', 'supervisor', 'admin')
                AND sa.department_id = p_department_id
                AND (
                    sa.jurisdiction_id IS NULL
                    OR EXISTS (
                        SELECT 1
                        FROM jsonb_array_elements_text(COALESCE(r.config_snapshot->'jurisdiction_ids', '[]'::jsonb)) AS jid(val)
                        WHERE jid.val = sa.jurisdiction_id::text
                    )
                )
          )
    ) THEN
        RAISE EXCEPTION 'Access denied: published AI employee scope does not cover caller jurisdiction.'
            USING ERRCODE = '42501';
    END IF;

    RETURN QUERY
    WITH caller_depts AS (
        SELECT DISTINCT sa.department_id
        FROM app.staff_assignments sa
        WHERE sa.user_id = v_actor_id
          AND sa.is_active = true
          AND sa.role IN ('officer', 'supervisor', 'admin')
          AND sa.department_id IS NOT NULL
          AND (p_department_id IS NULL OR sa.department_id = p_department_id)
    )
    SELECT
        d.id AS department_id,
        d.department_name,
        d.source_department_id,
        (r.id IS NOT NULL) AS published,
        CASE WHEN r.id IS NOT NULL THEN r.config_snapshot->>'employee_name' ELSE NULL END AS employee_name,
        CASE WHEN r.id IS NOT NULL THEN r.config_snapshot->>'purpose' ELSE NULL END AS purpose,
        CASE WHEN r.id IS NOT NULL THEN r.config_snapshot->>'model_provider' ELSE NULL END AS model_provider,
        CASE WHEN r.id IS NOT NULL THEN r.config_snapshot->>'model_name' ELSE NULL END AS model_name,
        CASE WHEN r.id IS NOT NULL THEN COALESCE(r.config_snapshot->>'scope_mode', 'department_all') ELSE NULL END AS scope_mode,
        CASE
            WHEN r.id IS NULL THEN '[]'::jsonb
            WHEN EXISTS (
                SELECT 1
                FROM app.staff_assignments sa
                WHERE sa.user_id = v_actor_id
                  AND sa.is_active = true
                  AND sa.role IN ('officer', 'supervisor', 'admin')
                  AND sa.department_id = d.id
                  AND sa.jurisdiction_id IS NULL
            ) OR COALESCE(r.config_snapshot->>'scope_mode', 'department_all') = 'department_all'
            THEN COALESCE(r.config_snapshot->'resolved_jurisdictions', '[]'::jsonb)
            ELSE COALESCE(
                (
                    SELECT jsonb_agg(jur_obj)
                    FROM jsonb_array_elements(COALESCE(r.config_snapshot->'resolved_jurisdictions', '[]'::jsonb)) AS jur_obj
                    WHERE EXISTS (
                        SELECT 1
                        FROM app.staff_assignments sa
                        WHERE sa.user_id = v_actor_id
                          AND sa.is_active = true
                          AND sa.role IN ('officer', 'supervisor', 'admin')
                          AND sa.department_id = d.id
                          AND sa.jurisdiction_id::text = jur_obj->>'id'
                    )
                ),
                '[]'::jsonb
            )
        END AS resolved_jurisdictions,
        CASE
            WHEN r.id IS NULL THEN '{}'::text[]
            ELSE COALESCE(
                (
                    SELECT array_agg(cap)
                    FROM jsonb_array_elements_text(COALESCE(r.config_snapshot->'enabled_capabilities', '[]'::jsonb)) AS cap
                ),
                '{}'::text[]
            )
        END AS enabled_capabilities,
        CASE
            WHEN r.id IS NULL THEN '[]'::jsonb
            ELSE COALESCE(
                (
                    SELECT jsonb_agg(
                        jsonb_build_object(
                            'tool_name', g->>'tool_name',
                            'permission_mode', g->>'permission_mode',
                            'scope_patterns', COALESCE(g->'scope_patterns', '[]'::jsonb)
                        )
                    )
                    FROM jsonb_array_elements(COALESCE(r.config_snapshot->'tool_grants', '[]'::jsonb)) AS g
                    WHERE COALESCE(g->>'permission_mode', 'require_approval') <> 'deny'
                ),
                '[]'::jsonb
            )
        END AS tool_grants,
        CASE
            WHEN r.id IS NULL THEN '[]'::jsonb
            ELSE COALESCE(
                (
                    SELECT jsonb_agg(
                        jsonb_build_object(
                            'connector_key', c->>'connector_key',
                            'connector_type', c->>'connector_type',
                            'display_name', c->>'display_name',
                            'scopes', COALESCE(c->'scopes', '[]'::jsonb),
                            'is_enabled', COALESCE((c->>'is_enabled')::boolean, true),
                            'verification_status', COALESCE(c->>'verification_status', 'unverified'),
                            'last_health_check_at', c->'last_health_check_at',
                            'last_health_detail', c->'last_health_detail'
                        )
                    )
                    FROM jsonb_array_elements(COALESCE(r.config_snapshot->'connector_bindings', '[]'::jsonb)) AS c
                ),
                '[]'::jsonb
            )
        END AS configured_connections,
        CASE WHEN r.id IS NOT NULL THEN r.config_snapshot->'escalation_policy' ELSE NULL END AS approval_requirements,
        r.id AS published_revision_id,
        r.revision_number AS published_revision_number,
        r.published_at
    FROM caller_depts cd
    JOIN app.departments d
      ON d.id = cd.department_id
    LEFT JOIN app.department_agents da
      ON da.department_id = d.id
    LEFT JOIN app.department_agent_revisions r
      ON r.id = da.active_published_revision_id
    WHERE r.id IS NULL
       OR COALESCE(r.config_snapshot->>'scope_mode', 'department_all') = 'department_all'
       OR EXISTS (
           SELECT 1
           FROM app.staff_assignments sa
           WHERE sa.user_id = v_actor_id
             AND sa.is_active = true
             AND sa.role IN ('officer', 'supervisor', 'admin')
             AND sa.department_id = d.id
             AND (
                 sa.jurisdiction_id IS NULL
                 OR EXISTS (
                     SELECT 1
                     FROM jsonb_array_elements_text(COALESCE(r.config_snapshot->'jurisdiction_ids', '[]'::jsonb)) AS jid(val)
                     WHERE jid.val = sa.jurisdiction_id::text
                 )
             )
       )
    ORDER BY d.department_name ASC;
END;
$$;

REVOKE ALL ON FUNCTION app.get_department_published_capabilities(uuid) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.get_department_published_capabilities(uuid) TO authenticated;
