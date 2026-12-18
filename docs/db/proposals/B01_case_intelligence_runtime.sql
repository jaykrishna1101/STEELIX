-- Proposal SQL for B01: Case Intelligence Runtime, Guardrails, Memory & Audit
-- To be reconciled serially by the migration steward before deployment.

CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE IF NOT EXISTS app.ai_case_sessions (
    session_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_user_id UUID NOT NULL,
    language_code TEXT NOT NULL DEFAULT 'en',
    turn_count INTEGER NOT NULL DEFAULT 0,
    bounded_state JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE app.ai_case_sessions ENABLE ROW LEVEL SECURITY;

CREATE POLICY ai_case_sessions_owner_isolation ON app.ai_case_sessions
    USING (owner_user_id = auth.uid())
    WITH CHECK (owner_user_id = auth.uid());

CREATE TABLE IF NOT EXISTS app.ai_case_audit_events (
    audit_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    trace_id TEXT NOT NULL,
    actor_user_id UUID NOT NULL,
    tool_name TEXT NOT NULL,
    outcome TEXT NOT NULL,
    blocked_reason TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ai_case_audit_actor_created
    ON app.ai_case_audit_events (actor_user_id, created_at DESC);

ALTER TABLE app.ai_case_audit_events ENABLE ROW LEVEL SECURITY;

CREATE POLICY ai_case_audit_owner_select ON app.ai_case_audit_events
    FOR SELECT
    USING (actor_user_id = auth.uid());

CREATE TABLE IF NOT EXISTS app.ai_case_metrics_events (
    event_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    domain TEXT NOT NULL DEFAULT 'case_operations' CHECK (domain = 'case_operations'),
    event_type TEXT NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    outcome TEXT NOT NULL,
    trace_id TEXT NOT NULL,
    model_version TEXT NOT NULL,
    latency_ms INTEGER NOT NULL CHECK (latency_ms >= 0),
    safe_dimensions JSONB NOT NULL DEFAULT '{}'::jsonb
);
