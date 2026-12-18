-- Proposed (unapplied) schema for A06 Human Support Handoff & Callback Tickets.
-- Requires migration-steward review and deployment. Do not apply automatically.

CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE IF NOT EXISTS app.support_handoff_tickets (
    ticket_id UUID PRIMARY KEY,
    session_id UUID NOT NULL,
    owner_user_id UUID NULL,
    owner_type TEXT NOT NULL CHECK (owner_type IN ('authenticated', 'anonymous')),
    anon_token_hash TEXT NULL,
    request_type TEXT NOT NULL CHECK (request_type IN ('human_handoff', 'callback_request')),
    status TEXT NOT NULL CHECK (
        status IN ('QUEUED', 'CALLBACK_SCHEDULED', 'IN_PROGRESS', 'COMPLETED', 'CANCELLED')
    ),
    consent_to_share_summary BOOLEAN NOT NULL CHECK (consent_to_share_summary = TRUE),
    summary TEXT NOT NULL,
    preferred_language TEXT NOT NULL CHECK (preferred_language IN ('en', 'hi', 'mr')),
    preferred_time_window TEXT NULL,
    contact_hint TEXT NULL,
    idempotency_key TEXT NOT NULL,
    assigned_rep_id UUID NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (session_id, idempotency_key)
);

ALTER TABLE app.support_handoff_tickets ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.support_handoff_tickets FORCE ROW LEVEL SECURITY;

GRANT SELECT, INSERT, UPDATE ON app.support_handoff_tickets TO hackfusion_app, authenticated;
