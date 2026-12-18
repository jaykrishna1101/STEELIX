-- Proposal SQL for B08: Resolution Verification & Dispute Assistance
-- Never marks grievances resolved, closed, or reopened autonomously.

CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE IF NOT EXISTS app.ai_resolution_verifications (
    verification_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id TEXT NOT NULL,
    resolution_summary TEXT NOT NULL,
    addressed_points TEXT[] NOT NULL DEFAULT '{}'::text[],
    unresolved_points TEXT[] NOT NULL DEFAULT '{}'::text[],
    citizen_explanation TEXT NOT NULL,
    recommends_reopen_or_dispute BOOLEAN NOT NULL DEFAULT FALSE,
    confidence NUMERIC(4,2) NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    official_status_changed BOOLEAN NOT NULL DEFAULT FALSE CHECK (official_status_changed = FALSE),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
