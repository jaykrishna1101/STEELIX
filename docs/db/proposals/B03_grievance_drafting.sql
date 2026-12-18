-- Proposal SQL for B03: Conversational Grievance Drafting
-- To be reconciled serially by the migration steward before deployment.

CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE IF NOT EXISTS app.ai_case_drafts (
    draft_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    citizen_user_id UUID NOT NULL,
    language_code TEXT NOT NULL DEFAULT 'en',
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    suggested_category_id TEXT,
    suggested_subcategory TEXT,
    suggested_department_code TEXT,
    suggested_priority TEXT NOT NULL DEFAULT 'MEDIUM',
    location JSONB NOT NULL DEFAULT '{}'::jsonb,
    evidence_ids TEXT[] NOT NULL DEFAULT '{}'::text[],
    field_states JSONB NOT NULL DEFAULT '{}'::jsonb,
    requires_explicit_submission BOOLEAN NOT NULL DEFAULT TRUE CHECK (requires_explicit_submission = TRUE),
    explicit_confirmed_at TIMESTAMPTZ,
    is_submitted BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE app.ai_case_drafts ENABLE ROW LEVEL SECURITY;

CREATE POLICY ai_case_drafts_owner_isolation ON app.ai_case_drafts
    USING (citizen_user_id = auth.uid())
    WITH CHECK (citizen_user_id = auth.uid());
