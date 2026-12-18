-- Prepared Phase 5 Governance Migration for P7, I6, and I5
-- NOTE: Prepared only. NOT applied to hosted Supabase.
-- Must be reviewed and applied by the designated migration steward.

BEGIN;

-- 1. Shared multi-worker rate limiting buckets for public APIs (I6 / P7)
CREATE TABLE IF NOT EXISTS app.public_rate_limits (
    client_fingerprint TEXT NOT NULL,
    endpoint_key TEXT NOT NULL,
    window_start TIMESTAMPTZ NOT NULL,
    request_count INTEGER NOT NULL DEFAULT 1,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (client_fingerprint, endpoint_key, window_start)
);

CREATE INDEX IF NOT EXISTS idx_public_rate_limits_window_start
    ON app.public_rate_limits (window_start);

ALTER TABLE app.public_rate_limits ENABLE ROW LEVEL SECURITY;

-- 2. Structured public API abuse & security monitoring events (I6)
CREATE TABLE IF NOT EXISTS app.public_security_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    event_type TEXT NOT NULL,
    endpoint_key TEXT NOT NULL,
    client_fingerprint TEXT NOT NULL,
    safe_detail TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_public_security_events_created_at
    ON app.public_security_events (created_at DESC);

ALTER TABLE app.public_security_events ENABLE ROW LEVEL SECURITY;

-- 3. Authorised report export job metadata (I5)
CREATE TABLE IF NOT EXISTS app.report_export_jobs (
    id UUID PRIMARY KEY,
    owner_user_id UUID NOT NULL,
    report_id TEXT NOT NULL,
    export_format TEXT NOT NULL CHECK (export_format IN ('csv', 'xlsx', 'pdf')),
    data_source TEXT NOT NULL CHECK (data_source IN ('LIVE_OPERATIONAL', 'SYNTHETIC_DEMO')),
    row_count INTEGER NOT NULL CHECK (row_count >= 0),
    sha256 TEXT NOT NULL,
    p1_audit_event_id UUID,
    correlation_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_report_export_jobs_owner
    ON app.report_export_jobs (owner_user_id, created_at DESC);

ALTER TABLE app.report_export_jobs ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS report_export_jobs_owner_select ON app.report_export_jobs;
CREATE POLICY report_export_jobs_owner_select
    ON app.report_export_jobs
    FOR SELECT
    TO authenticated
    USING (owner_user_id = auth.uid());

COMMIT;
