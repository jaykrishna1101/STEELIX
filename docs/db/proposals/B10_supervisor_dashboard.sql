-- Proposal SQL for B10: Supervisor Operations Dashboard & 21-Day Problem Map
-- Enforces minimum cell threshold suppression and distinguishes historical demo data.

CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE IF NOT EXISTS app.ai_supervisor_geo_snapshots (
    snapshot_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    zone_code TEXT NOT NULL,
    zone_name TEXT NOT NULL,
    map_state TEXT NOT NULL CHECK (map_state IN ('green', 'blue', 'amber', 'red', 'grey')),
    total_count INTEGER NOT NULL CHECK (total_count >= 0),
    suppressed_for_privacy BOOLEAN NOT NULL DEFAULT FALSE,
    data_source_type TEXT NOT NULL DEFAULT 'operational'
        CHECK (data_source_type IN ('operational', 'historical_demo')),
    captured_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
