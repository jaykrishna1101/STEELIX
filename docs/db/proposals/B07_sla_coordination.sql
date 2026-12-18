-- Proposal SQL for B07: Proactive SLA Coordination & Follow-up Agent
-- Uses authoritative O5/O10 SLA due dates; never invents deadlines or mutates status.

CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE IF NOT EXISTS app.ai_sla_followup_recommendations (
    followup_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id TEXT NOT NULL,
    trigger_type TEXT NOT NULL,
    authoritative_sla_due_at TIMESTAMPTZ,
    recommended_action TEXT NOT NULL,
    escalation_context_summary TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    mutated_case_status BOOLEAN NOT NULL DEFAULT FALSE CHECK (mutated_case_status = FALSE),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
