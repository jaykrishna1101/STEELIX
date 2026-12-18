-- Proposal SQL for B02: Multimodal Evidence Understanding
-- To be reconciled serially by the migration steward before deployment.

CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE IF NOT EXISTS app.ai_evidence_analyses (
    analysis_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    evidence_id TEXT NOT NULL,
    owner_user_id UUID NOT NULL,
    mime_type TEXT NOT NULL,
    visible_observations JSONB NOT NULL DEFAULT '[]'::jsonb,
    issue_characteristics TEXT[] NOT NULL DEFAULT '{}'::text[],
    relevance_hint TEXT NOT NULL,
    quality_feedback TEXT,
    confidence NUMERIC(4,2) NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    confidence_band TEXT NOT NULL,
    uncertainty_notes TEXT[] NOT NULL DEFAULT '{}'::text[],
    is_official_verification BOOLEAN NOT NULL DEFAULT FALSE CHECK (is_official_verification = FALSE),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE app.ai_evidence_analyses ENABLE ROW LEVEL SECURITY;

CREATE POLICY ai_evidence_analyses_owner_select ON app.ai_evidence_analyses
    FOR SELECT
    USING (owner_user_id = auth.uid());
