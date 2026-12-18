-- Phase 6: Department Knowledge Sources, Scoped Vector RAG Chunks, and Related-Incident Matching

-- -----------------------------------------------------------------------------
-- 1. Versioned, ACL-Scoped Department Knowledge Sources
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app.department_knowledge_sources (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    department_id uuid NOT NULL REFERENCES app.departments(id) ON DELETE RESTRICT,
    jurisdiction_id uuid NULL REFERENCES app.jurisdictions(id) ON DELETE SET NULL,
    source_key text NOT NULL CHECK (source_key ~ '^[a-z0-9][a-z0-9_-]{1,80}$'),
    title text NOT NULL CHECK (length(trim(title)) BETWEEN 2 AND 240),
    source_type text NOT NULL CHECK (
        source_type IN ('procedure', 'policy', 'circular', 'faq', 'sla_rule')
    ),
    content_body text NOT NULL CHECK (length(trim(content_body)) >= 1),
    content_sha256 text NOT NULL,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    effective_from timestamptz NULL,
    effective_to timestamptz NULL,
    retention_until timestamptz NULL,
    access_classification text NOT NULL DEFAULT 'department_private' CHECK (
        access_classification IN ('public_policy', 'department_private', 'restricted_internal')
    ),
    cross_department_readable boolean NOT NULL DEFAULT false,
    ingestion_status text NOT NULL DEFAULT 'pending' CHECK (
        ingestion_status IN ('pending', 'indexed', 'stale', 'failed_provider', 'revoked', 'deleted')
    ),
    embedding_model text NULL,
    embedding_version text NULL,
    embedding_dimensions integer NULL,
    is_active boolean NOT NULL DEFAULT true,
    revoked_at timestamptz NULL,
    deleted_at timestamptz NULL,
    last_indexed_at timestamptz NULL,
    last_error_code text NULL,
    last_error_detail text NULL,
    created_by_user_id uuid NULL REFERENCES auth.users(id) ON DELETE SET NULL,
    updated_by_user_id uuid NULL REFERENCES auth.users(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (department_id, source_key)
);

CREATE INDEX IF NOT EXISTS idx_dept_knowledge_sources_dept_status
    ON app.department_knowledge_sources (department_id, ingestion_status, is_active);

DROP TRIGGER IF EXISTS trg_department_knowledge_sources_touch ON app.department_knowledge_sources;
CREATE TRIGGER trg_department_knowledge_sources_touch
    BEFORE UPDATE ON app.department_knowledge_sources
    FOR EACH ROW
    EXECUTE FUNCTION app.touch_department_ai_updated_at();

-- -----------------------------------------------------------------------------
-- 2. Department Knowledge Chunks with Embedding-Space Metadata
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app.department_knowledge_chunks (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id uuid NOT NULL
        REFERENCES app.department_knowledge_sources(id) ON DELETE CASCADE,
    department_id uuid NOT NULL REFERENCES app.departments(id) ON DELETE RESTRICT,
    jurisdiction_id uuid NULL REFERENCES app.jurisdictions(id) ON DELETE SET NULL,
    chunk_index integer NOT NULL CHECK (chunk_index >= 0),
    chunk_text text NOT NULL,
    content_sha256 text NOT NULL,
    embedding_model text NULL,
    embedding_version text NULL,
    embedding_dimensions integer NULL,
    embedding_values double precision[] NULL,
    embedding_vec extensions.vector NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_dept_knowledge_chunks_dept
    ON app.department_knowledge_chunks (department_id, source_id);

-- -----------------------------------------------------------------------------
-- 3. Grievance Semantic & Image Feature Index (Scoped Server-Side Candidates)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app.grievance_similarity_features (
    grievance_id uuid PRIMARY KEY REFERENCES app.grievances(id) ON DELETE CASCADE,
    department_id uuid NOT NULL REFERENCES app.departments(id) ON DELETE RESTRICT,
    jurisdiction_id uuid NULL REFERENCES app.jurisdictions(id) ON DELETE SET NULL,
    text_sha256 text NOT NULL,
    embedding_model text NULL,
    embedding_version text NULL,
    embedding_dimensions integer NULL,
    text_embedding double precision[] NULL,
    image_model text NULL,
    image_version text NULL,
    image_feature_vector double precision[] NULL,
    indexed_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_grievance_sim_features_dept
    ON app.grievance_similarity_features (department_id, jurisdiction_id);

DROP TRIGGER IF EXISTS trg_grievance_similarity_features_touch ON app.grievance_similarity_features;
CREATE TRIGGER trg_grievance_similarity_features_touch
    BEFORE UPDATE ON app.grievance_similarity_features
    FOR EACH ROW
    EXECUTE FUNCTION app.touch_department_ai_updated_at();

-- -----------------------------------------------------------------------------
-- 4. Extend app.incident_grievance_links with AI suggestion provenance & audit
-- -----------------------------------------------------------------------------
ALTER TABLE app.incident_grievance_links
    ADD COLUMN IF NOT EXISTS source_grievance_id uuid NULL REFERENCES app.grievances(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS similarity_score numeric(4,3) NULL CHECK (
        similarity_score IS NULL OR (similarity_score >= 0 AND similarity_score <= 1)
    ),
    ADD COLUMN IF NOT EXISTS match_type text NULL,
    ADD COLUMN IF NOT EXISTS explanation text NULL,
    ADD COLUMN IF NOT EXISTS model_provider text NULL,
    ADD COLUMN IF NOT EXISTS model_name text NULL,
    ADD COLUMN IF NOT EXISTS created_by_user_id uuid NULL REFERENCES auth.users(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS updated_at timestamptz NOT NULL DEFAULT now();

DROP TRIGGER IF EXISTS trg_incident_grievance_links_touch ON app.incident_grievance_links;
CREATE TRIGGER trg_incident_grievance_links_touch
    BEFORE UPDATE ON app.incident_grievance_links
    FOR EACH ROW
    EXECUTE FUNCTION app.touch_department_ai_updated_at();

-- -----------------------------------------------------------------------------
-- 5. Strict Pre-Retrieval Access Control & Staff RLS Policies
-- -----------------------------------------------------------------------------
REVOKE ALL ON TABLE app.department_knowledge_sources FROM PUBLIC, anon;
REVOKE ALL ON TABLE app.department_knowledge_chunks FROM PUBLIC, anon;
REVOKE ALL ON TABLE app.grievance_similarity_features FROM PUBLIC, anon;
REVOKE ALL ON TABLE app.incidents FROM PUBLIC, anon;
REVOKE ALL ON TABLE app.incident_grievance_links FROM PUBLIC, anon;

GRANT SELECT ON TABLE app.department_knowledge_sources TO authenticated;
GRANT SELECT ON TABLE app.department_knowledge_chunks TO authenticated;
GRANT SELECT ON TABLE app.grievance_similarity_features TO authenticated;
GRANT SELECT ON TABLE app.incidents TO authenticated;
GRANT SELECT ON TABLE app.incident_grievance_links TO authenticated;

ALTER TABLE app.department_knowledge_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_knowledge_sources FORCE ROW LEVEL SECURITY;
ALTER TABLE app.department_knowledge_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_knowledge_chunks FORCE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_similarity_features ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_similarity_features FORCE ROW LEVEL SECURITY;
ALTER TABLE app.incidents ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.incidents FORCE ROW LEVEL SECURITY;
ALTER TABLE app.incident_grievance_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.incident_grievance_links FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS dept_knowledge_sources_staff_select ON app.department_knowledge_sources;
CREATE POLICY dept_knowledge_sources_staff_select ON app.department_knowledge_sources
    FOR SELECT TO authenticated
    USING (
        app.is_platform_admin(app.current_actor_id())
        OR (
            is_active = true
            AND deleted_at IS NULL
            AND revoked_at IS NULL
            AND (
                access_classification = 'public_policy'
                OR cross_department_readable = true
                OR EXISTS (
                    SELECT 1 FROM app.staff_assignments sa
                    WHERE sa.user_id = app.current_actor_id()
                      AND sa.is_active = true
                      AND sa.role IN ('officer', 'supervisor', 'admin')
                      AND sa.department_id = app.department_knowledge_sources.department_id
                      AND (
                          sa.jurisdiction_id IS NULL
                          OR app.department_knowledge_sources.jurisdiction_id IS NULL
                          OR sa.jurisdiction_id = app.department_knowledge_sources.jurisdiction_id
                      )
                )
            )
        )
    );

DROP POLICY IF EXISTS dept_knowledge_chunks_staff_select ON app.department_knowledge_chunks;
CREATE POLICY dept_knowledge_chunks_staff_select ON app.department_knowledge_chunks
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.department_knowledge_sources s
            WHERE s.id = app.department_knowledge_chunks.source_id
              AND (
                  app.is_platform_admin(app.current_actor_id())
                  OR (
                      s.is_active = true
                      AND s.deleted_at IS NULL
                      AND s.revoked_at IS NULL
                      AND (
                          s.access_classification = 'public_policy'
                          OR s.cross_department_readable = true
                          OR EXISTS (
                              SELECT 1 FROM app.staff_assignments sa
                              WHERE sa.user_id = app.current_actor_id()
                                AND sa.is_active = true
                                AND sa.role IN ('officer', 'supervisor', 'admin')
                                AND sa.department_id = s.department_id
                                AND (
                                    sa.jurisdiction_id IS NULL
                                    OR s.jurisdiction_id IS NULL
                                    OR sa.jurisdiction_id = s.jurisdiction_id
                                )
                          )
                      )
                  )
              )
        )
    );

DROP POLICY IF EXISTS grievance_sim_features_staff_select ON app.grievance_similarity_features;
CREATE POLICY grievance_sim_features_staff_select ON app.grievance_similarity_features
    FOR SELECT TO authenticated
    USING (
        app.is_platform_admin(app.current_actor_id())
        OR EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('officer', 'supervisor', 'admin')
              AND sa.department_id = app.grievance_similarity_features.department_id
              AND (
                  sa.jurisdiction_id IS NULL
                  OR app.grievance_similarity_features.jurisdiction_id IS NULL
                  OR sa.jurisdiction_id = app.grievance_similarity_features.jurisdiction_id
              )
        )
    );

DROP POLICY IF EXISTS incidents_staff_select ON app.incidents;
CREATE POLICY incidents_staff_select ON app.incidents
    FOR SELECT TO authenticated
    USING (
        app.is_platform_admin(app.current_actor_id())
        OR EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('officer', 'supervisor', 'admin')
              AND sa.department_id = app.incidents.department_id
              AND (
                  sa.jurisdiction_id IS NULL
                  OR app.incidents.jurisdiction_id IS NULL
                  OR sa.jurisdiction_id = app.incidents.jurisdiction_id
              )
        )
    );

DROP POLICY IF EXISTS incident_links_staff_select ON app.incident_grievance_links;
CREATE POLICY incident_links_staff_select ON app.incident_grievance_links
    FOR SELECT TO authenticated
    USING (
        app.is_platform_admin(app.current_actor_id())
        OR EXISTS (
            SELECT 1 FROM app.incidents inc
            JOIN app.staff_assignments sa
              ON sa.user_id = app.current_actor_id()
             AND sa.is_active = true
             AND sa.role IN ('officer', 'supervisor', 'admin')
             AND sa.department_id = inc.department_id
            WHERE inc.id = app.incident_grievance_links.incident_id
              AND (
                  sa.jurisdiction_id IS NULL
                  OR inc.jurisdiction_id IS NULL
                  OR sa.jurisdiction_id = inc.jurisdiction_id
              )
        )
    );
