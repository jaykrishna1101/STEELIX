-- Proposal SQL for B06: Officer Investigation Copilot & SOP Knowledge
-- Strictly separates officer-only internal summaries from citizen-visible replies.

CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE IF NOT EXISTS app.ai_officer_sops (
    sop_id TEXT PRIMARY KEY,
    department_code TEXT NOT NULL,
    title TEXT NOT NULL,
    guidance TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS app.ai_copilot_briefs (
    brief_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id TEXT NOT NULL,
    officer_user_id UUID NOT NULL,
    case_summary TEXT NOT NULL,
    investigation_checklist TEXT[] NOT NULL DEFAULT '{}'::text[],
    sop_references TEXT[] NOT NULL DEFAULT '{}'::text[],
    draft_citizen_reply TEXT,
    is_draft_only BOOLEAN NOT NULL DEFAULT TRUE CHECK (is_draft_only = TRUE),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
