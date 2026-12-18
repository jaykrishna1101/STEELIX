-- Proposal SQL for B04: AI Classification, Triage & Routing Recommendations
-- To be reconciled serially by the migration steward before deployment.

CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE IF NOT EXISTS app.ai_triage_recommendations (
    recommendation_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    draft_or_grievance_id TEXT NOT NULL,
    recommended_category_id TEXT,
    recommended_subcategory TEXT,
    recommended_department_code TEXT,
    recommended_jurisdiction_code TEXT,
    recommended_priority TEXT NOT NULL DEFAULT 'MEDIUM',
    urgency_rationale TEXT NOT NULL,
    missing_details TEXT[] NOT NULL DEFAULT '{}'::text[],
    service_guidelines TEXT[] NOT NULL DEFAULT '{}'::text[],
    confidence NUMERIC(4,2) NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    confidence_band TEXT NOT NULL,
    catalogue_validated BOOLEAN NOT NULL DEFAULT FALSE,
    requires_human_review BOOLEAN NOT NULL DEFAULT TRUE,
    is_autonomous_assignment BOOLEAN NOT NULL DEFAULT FALSE CHECK (is_autonomous_assignment = FALSE),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
