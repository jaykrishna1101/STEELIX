-- Proposed (unapplied) schema for A09 Citizen Support Telemetry Events.
-- Requires migration-steward review and deployment. Do not apply automatically.

CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE IF NOT EXISTS app.support_telemetry_events (
    event_id UUID PRIMARY KEY,
    domain TEXT NOT NULL CHECK (domain = 'citizen_support'),
    event_type TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN ('success', 'unresolved', 'blocked', 'failed')),
    trace_id TEXT NOT NULL,
    safe_dimensions JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_support_telemetry_events_type_time
    ON app.support_telemetry_events (event_type, created_at DESC);

GRANT SELECT, INSERT ON app.support_telemetry_events TO hackfusion_app, authenticated;
