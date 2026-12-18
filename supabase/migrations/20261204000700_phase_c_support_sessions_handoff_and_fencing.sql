-- Migration: Phase C Canonical Support Sessions, Handoff Tickets & Workflow Job Cancel State
-- Promotes docs/db/proposals/A01 & A06 tables into the canonical supabase/migrations chain,
-- aligned with PostgresSupportSessionRepository and PostgresHandoffTicketRepository, and adds
-- CANCELLED state fencing to app.workflow_jobs.

-- =============================================================================
-- 1. Citizen Support Sessions & Bounded Messages (A01)
-- =============================================================================
CREATE TABLE IF NOT EXISTS app.support_sessions (
    session_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_user_id uuid NULL REFERENCES app.user_profiles(id) ON DELETE CASCADE,
    anon_token_hash text NULL,
    owner_type text NOT NULL CHECK (owner_type IN ('citizen', 'anonymous')),
    status text NOT NULL DEFAULT 'ACTIVE'
        CHECK (status IN ('ACTIVE', 'WAITING_HUMAN', 'IDLE_EXPIRED', 'CLOSED')),
    preferred_language text NOT NULL DEFAULT 'en'
        CHECK (preferred_language IN ('en', 'hi', 'mr')),
    conversation_state jsonb NOT NULL DEFAULT '{}'::jsonb,
    last_activity_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT chk_support_session_owner_consistency CHECK (
        (owner_type = 'citizen' AND owner_user_id IS NOT NULL AND anon_token_hash IS NULL)
        OR
        (owner_type = 'anonymous' AND owner_user_id IS NULL AND anon_token_hash IS NOT NULL)
    ),
    CONSTRAINT chk_support_session_expiry_after_create CHECK (expires_at > created_at)
);

CREATE INDEX IF NOT EXISTS idx_support_sessions_owner
    ON app.support_sessions (owner_user_id, expires_at DESC)
    WHERE owner_user_id IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_support_sessions_anon_token_hash
    ON app.support_sessions (anon_token_hash)
    WHERE anon_token_hash IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_support_sessions_expires_at
    ON app.support_sessions (expires_at);

CREATE TABLE IF NOT EXISTS app.support_messages (
    message_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id uuid NOT NULL REFERENCES app.support_sessions(session_id) ON DELETE CASCADE,
    turn_index integer NOT NULL CHECK (turn_index >= 0),
    role text NOT NULL CHECK (role IN ('citizen', 'assistant', 'system_notice', 'human_agent')),
    content text NOT NULL CHECK (char_length(content) BETWEEN 1 AND 4000),
    language text NOT NULL DEFAULT 'en',
    intent text NULL,
    citations jsonb NOT NULL DEFAULT '[]'::jsonb,
    tool_calls_summary jsonb NOT NULL DEFAULT '[]'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_support_messages_session_turn UNIQUE (session_id, turn_index)
);

CREATE INDEX IF NOT EXISTS idx_support_messages_session_created
    ON app.support_messages (session_id, created_at DESC);

-- =============================================================================
-- 2. Human Support Handoff & Callback Tickets (A06)
-- =============================================================================
CREATE TABLE IF NOT EXISTS app.support_handoff_tickets (
    ticket_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id uuid NOT NULL REFERENCES app.support_sessions(session_id) ON DELETE CASCADE,
    owner_user_id uuid NULL REFERENCES app.user_profiles(id) ON DELETE SET NULL,
    anon_token_hash text NULL,
    request_type text NOT NULL CHECK (request_type IN ('human_handoff', 'callback_request')),
    status text NOT NULL CHECK (
        status IN ('QUEUED', 'CALLBACK_SCHEDULED', 'IN_PROGRESS', 'COMPLETED', 'CANCELLED')
    ),
    consent_to_share_summary boolean NOT NULL CHECK (consent_to_share_summary = true),
    summary text NOT NULL,
    preferred_language text NOT NULL CHECK (preferred_language IN ('en', 'hi', 'mr')),
    preferred_time_window text NULL,
    contact_hint text NULL,
    idempotency_key text NOT NULL,
    assigned_rep_id uuid NULL REFERENCES app.user_profiles(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (session_id, idempotency_key)
);

CREATE INDEX IF NOT EXISTS idx_support_handoff_session
    ON app.support_handoff_tickets (session_id, created_at DESC);

-- =============================================================================
-- 3. Least-Privilege Grants & RLS for Support Tables
-- =============================================================================
REVOKE ALL ON TABLE
    app.support_sessions,
    app.support_messages,
    app.support_handoff_tickets
FROM PUBLIC;

DO $$
DECLARE
    tbl text;
    support_tables text[] := ARRAY[
        'app.support_sessions',
        'app.support_messages',
        'app.support_handoff_tickets'
    ];
BEGIN
    FOREACH tbl IN ARRAY support_tables LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE format('REVOKE ALL ON TABLE %s FROM anon', tbl);
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE format('GRANT SELECT, INSERT, UPDATE ON TABLE %s TO authenticated', tbl);
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'loksuno_service_worker') THEN
            EXECUTE format('GRANT SELECT, INSERT, UPDATE ON TABLE %s TO loksuno_service_worker', tbl);
            EXECUTE format('DROP POLICY IF EXISTS backend_worker_scoped_access ON %s', tbl);
            EXECUTE format(
                'CREATE POLICY backend_worker_scoped_access ON %s FOR ALL TO loksuno_service_worker '
                'USING (current_setting(''app.execution_context'', true) = ''backend_worker'') '
                'WITH CHECK (current_setting(''app.execution_context'', true) = ''backend_worker'')',
                tbl
            );
        END IF;
    END LOOP;
END
$$;

ALTER TABLE app.support_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.support_sessions FORCE ROW LEVEL SECURITY;
ALTER TABLE app.support_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.support_messages FORCE ROW LEVEL SECURITY;
ALTER TABLE app.support_handoff_tickets ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.support_handoff_tickets FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS support_sessions_citizen_owner_all ON app.support_sessions;
CREATE POLICY support_sessions_citizen_owner_all ON app.support_sessions
    FOR ALL TO authenticated
    USING (owner_type = 'citizen' AND owner_user_id = app.current_actor_id())
    WITH CHECK (owner_type = 'citizen' AND owner_user_id = app.current_actor_id());

DROP POLICY IF EXISTS support_messages_citizen_owner_all ON app.support_messages;
CREATE POLICY support_messages_citizen_owner_all ON app.support_messages
    FOR ALL TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.support_sessions s
            WHERE s.session_id = support_messages.session_id
              AND s.owner_type = 'citizen'
              AND s.owner_user_id = app.current_actor_id()
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM app.support_sessions s
            WHERE s.session_id = support_messages.session_id
              AND s.owner_type = 'citizen'
              AND s.owner_user_id = app.current_actor_id()
        )
    );

DROP POLICY IF EXISTS support_handoff_owner_select_update ON app.support_handoff_tickets;
CREATE POLICY support_handoff_owner_select_update ON app.support_handoff_tickets
    FOR ALL TO authenticated
    USING (owner_user_id IS NOT NULL AND owner_user_id = app.current_actor_id())
    WITH CHECK (owner_user_id IS NOT NULL AND owner_user_id = app.current_actor_id());

-- =============================================================================
-- 4. Permit CANCELLED Status in app.workflow_jobs for Worker / Run Fencing
-- =============================================================================
ALTER TABLE app.workflow_jobs
    DROP CONSTRAINT IF EXISTS workflow_jobs_status_check;

ALTER TABLE app.workflow_jobs
    ADD CONSTRAINT workflow_jobs_status_check CHECK (
        status IN ('PENDING', 'LEASED', 'COMPLETED', 'FAILED', 'DEAD_LETTER', 'CANCELLED')
    );

-- =============================================================================
-- 5. Worker Role Grants for Phase 2/3/4 Runtime & Checkpoint SECURITY DEFINER RPCs
-- =============================================================================
DO $$
DECLARE
    tbl text;
    cp_tables text[] := ARRAY[
        'app.department_ai_checkpoints',
        'app.department_ai_checkpoint_blobs',
        'app.department_ai_checkpoint_writes',
        'app.department_ai_tool_invocations'
    ];
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'loksuno_service_worker') THEN
        FOREACH tbl IN ARRAY cp_tables LOOP
            IF to_regclass(tbl) IS NOT NULL THEN
                EXECUTE format('GRANT SELECT, INSERT, UPDATE ON TABLE %s TO loksuno_service_worker', tbl);
                EXECUTE format('DROP POLICY IF EXISTS backend_worker_scoped_access ON %s', tbl);
                EXECUTE format(
                    'CREATE POLICY backend_worker_scoped_access ON %s FOR ALL TO loksuno_service_worker '
                    'USING (current_setting(''app.execution_context'', true) = ''backend_worker'') '
                    'WITH CHECK (current_setting(''app.execution_context'', true) = ''backend_worker'')',
                    tbl
                );
            END IF;
        END LOOP;
    END IF;
END
$$;

GRANT EXECUTE ON FUNCTION app.claim_department_work_item_run(uuid, text) TO loksuno_service_worker;
GRANT EXECUTE ON FUNCTION app.finish_department_ai_run(
    uuid, text, integer, integer, integer, text, text, jsonb, jsonb, integer
) TO loksuno_service_worker;
GRANT EXECUTE ON FUNCTION app.put_department_ai_checkpoint(
    uuid, text, text, text, text, text, text, text, jsonb
) TO loksuno_service_worker;
GRANT EXECUTE ON FUNCTION app.put_department_ai_checkpoint_writes(
    uuid, text, text, text, text, jsonb
) TO loksuno_service_worker;
GRANT EXECUTE ON FUNCTION app.load_department_ai_checkpoint_bundle(uuid, text) TO loksuno_service_worker;
GRANT EXECUTE ON FUNCTION app.get_department_ai_tool_invocation(uuid, text) TO loksuno_service_worker;
GRANT EXECUTE ON FUNCTION app.record_department_ai_tool_invocation(
    uuid, text, text, boolean, text, jsonb, jsonb
) TO loksuno_service_worker;
GRANT EXECUTE ON FUNCTION app.record_grievance_triage_result(
    uuid, text, text, text, text, text, text, text, text, uuid, text, uuid, text, text,
    numeric, text, text, jsonb, jsonb, text, jsonb, boolean, jsonb, boolean, text, text
) TO loksuno_service_worker;
