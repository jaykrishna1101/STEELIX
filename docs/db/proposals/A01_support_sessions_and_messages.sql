-- =============================================================================
-- LokSuno AI — A01 Proposal: Citizen Support Sessions & Bounded Messages
-- Status: PROPOSED (For Migration Steward Review — NOT applied in A01)
-- Reason:
--   Existing workflow tables (app.workflow_runs, app.workflow_jobs) are tied to
--   grievance processing lifecycles and cannot safely represent anonymous
--   public support sessions, hashed opaque tokens, or bounded 24h/2h TTL chat
--   state without distorting grievance-domain foreign keys and RLS.
-- =============================================================================

CREATE TABLE IF NOT EXISTS app.support_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_user_id UUID NULL REFERENCES app.user_profiles(id) ON DELETE CASCADE,
    anon_token_hash TEXT NULL,
    owner_type TEXT NOT NULL CHECK (owner_type IN ('citizen', 'anonymous')),
    status TEXT NOT NULL DEFAULT 'ACTIVE'
        CHECK (status IN ('ACTIVE', 'WAITING_HUMAN', 'IDLE_EXPIRED', 'CLOSED')),
    preferred_language TEXT NOT NULL DEFAULT 'en'
        CHECK (preferred_language IN ('en', 'hi', 'mr')),
    conversation_state JSONB NOT NULL DEFAULT '{}'::jsonb,
    last_activity_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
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
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID NOT NULL REFERENCES app.support_sessions(id) ON DELETE CASCADE,
    turn_index INTEGER NOT NULL CHECK (turn_index >= 0),
    role TEXT NOT NULL CHECK (role IN ('citizen', 'assistant', 'system_notice', 'human_agent')),
    content TEXT NOT NULL CHECK (char_length(content) BETWEEN 1 AND 4000),
    language TEXT NOT NULL DEFAULT 'en',
    intent TEXT NULL,
    citations JSONB NOT NULL DEFAULT '[]'::jsonb,
    tool_calls_summary JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_support_messages_session_turn UNIQUE (session_id, turn_index)
);

CREATE INDEX IF NOT EXISTS idx_support_messages_session_created
    ON app.support_messages (session_id, created_at DESC);

-- Enable and force Row-Level Security
ALTER TABLE app.support_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.support_sessions FORCE ROW LEVEL SECURITY;
ALTER TABLE app.support_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.support_messages FORCE ROW LEVEL SECURITY;

-- Owner-scoped RLS for authenticated citizens (anonymous sessions are mediated
-- server-side via hashed opaque token verification and never exposed via anon JWT)
DROP POLICY IF EXISTS support_sessions_citizen_owner_all ON app.support_sessions;
CREATE POLICY support_sessions_citizen_owner_all
    ON app.support_sessions
    FOR ALL
    TO authenticated
    USING (owner_type = 'citizen' AND owner_user_id = app.current_actor_id())
    WITH CHECK (owner_type = 'citizen' AND owner_user_id = app.current_actor_id());

DROP POLICY IF EXISTS support_messages_citizen_owner_select ON app.support_messages;
CREATE POLICY support_messages_citizen_owner_select
    ON app.support_messages
    FOR SELECT
    TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM app.support_sessions s
            WHERE s.id = support_messages.session_id
              AND s.owner_type = 'citizen'
              AND s.owner_user_id = app.current_actor_id()
        )
    );

DROP POLICY IF EXISTS support_messages_citizen_owner_insert ON app.support_messages;
CREATE POLICY support_messages_citizen_owner_insert
    ON app.support_messages
    FOR INSERT
    TO authenticated
    WITH CHECK (
        EXISTS (
            SELECT 1
            FROM app.support_sessions s
            WHERE s.id = support_messages.session_id
              AND s.owner_type = 'citizen'
              AND s.owner_user_id = app.current_actor_id()
        )
    );

-- Retention & expiration note:
--   Authenticated sessions expire after 24 hours of inactivity.
--   Anonymous sessions expire after 2 hours of inactivity.
--   Scheduled archival/purge removes expired sessions > 7 days old (CASCADE deletes messages).
