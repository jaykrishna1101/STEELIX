-- Proposal SQL for B09: Case AI Metrics, Audit & Evaluation
-- Distinguishes AI suggestions/drafts from official citizen submissions and officer decisions.

CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE IF NOT EXISTS app.ai_case_evaluation_runs (
    run_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    total_scenarios INTEGER NOT NULL,
    passed_scenarios INTEGER NOT NULL,
    all_passed BOOLEAN NOT NULL,
    results JSONB NOT NULL DEFAULT '[]'::jsonb,
    executed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
