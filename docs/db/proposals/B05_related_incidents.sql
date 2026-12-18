-- Proposal SQL for B05: Duplicate and Related-Incident Detection
-- Preserves individual citizen grievance references; never auto-merges or deletes.

CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE IF NOT EXISTS app.ai_related_incident_suggestions (
    suggestion_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_grievance_id TEXT NOT NULL,
    target_grievance_id TEXT NOT NULL,
    target_reference TEXT NOT NULL,
    match_type TEXT NOT NULL,
    similarity_score NUMERIC(4,2) NOT NULL CHECK (similarity_score >= 0 AND similarity_score <= 1),
    matched_signals TEXT[] NOT NULL DEFAULT '{}'::text[],
    explanation TEXT NOT NULL,
    preserve_individual_references BOOLEAN NOT NULL DEFAULT TRUE CHECK (preserve_individual_references = TRUE),
    auto_merged BOOLEAN NOT NULL DEFAULT FALSE CHECK (auto_merged = FALSE),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
