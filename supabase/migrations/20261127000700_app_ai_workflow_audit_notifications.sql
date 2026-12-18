-- Migration 0007: AI assessments, deterministic policy decisions, workflow execution, audit & in-app notifications
-- Initial notifications are strictly IN-APP ONLY (no email/SMS/WhatsApp delivery tables).

CREATE TABLE IF NOT EXISTS app.workflow_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NULL REFERENCES app.grievances(id) ON DELETE SET NULL,
    workflow_name text NOT NULL,
    status text NOT NULL DEFAULT 'QUEUED' CHECK (
        status IN ('QUEUED', 'RUNNING', 'WAITING_HUMAN', 'SUCCEEDED', 'FAILED', 'CANCELLED')
    ),
    correlation_id uuid NOT NULL,
    started_at timestamptz NULL,
    completed_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.ai_assessments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    workflow_run_id uuid NULL REFERENCES app.workflow_runs(id) ON DELETE SET NULL,
    assessment_kind text NOT NULL,
    provider_name text NOT NULL,
    model_name text NOT NULL,
    suggested_category_id text NULL REFERENCES app.category_master(category_id),
    suggested_priority text NULL CHECK (
        suggested_priority IS NULL OR suggested_priority IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')
    ),
    confidence numeric(4, 3) NULL CHECK (
        confidence IS NULL OR (confidence >= 0 AND confidence <= 1)
    ),
    provenance_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
    safe_summary text NULL,
    redaction_verified boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.policy_decisions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    category_id text NOT NULL REFERENCES app.category_master(category_id),
    policy_version text NOT NULL,
    sensitive boolean NOT NULL,
    identity_hiding boolean NOT NULL,
    auto_resolution_allowed boolean NOT NULL,
    requires_human_review boolean NOT NULL,
    decision_outcome text NOT NULL,
    decided_by_kind text NOT NULL CHECK (
        decided_by_kind IN ('policy_engine', 'officer', 'supervisor', 'admin')
    ),
    decided_by_user_id uuid NULL REFERENCES app.user_profiles(id),
    reason_code text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.execution_events (
    seq_id bigint GENERATED ALWAYS AS IDENTITY UNIQUE NOT NULL,
    event_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workflow_run_id uuid NULL REFERENCES app.workflow_runs(id) ON DELETE CASCADE,
    grievance_id uuid NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    event_type text NOT NULL,
    schema_version integer NOT NULL DEFAULT 1,
    actor_kind text NOT NULL CHECK (
        actor_kind IN ('citizen', 'officer', 'supervisor', 'agent', 'system')
    ),
    actor_id text NOT NULL,
    correlation_id uuid NOT NULL,
    causation_id uuid NULL,
    safe_payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    occurred_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.workflow_jobs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    job_type text NOT NULL,
    grievance_id uuid NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    workflow_run_id uuid NULL REFERENCES app.workflow_runs(id) ON DELETE CASCADE,
    idempotency_key text NOT NULL UNIQUE,
    status text NOT NULL DEFAULT 'PENDING' CHECK (
        status IN ('PENDING', 'LEASED', 'COMPLETED', 'FAILED', 'DEAD_LETTER')
    ),
    attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    lease_owner text NULL,
    lease_until timestamptz NULL,
    next_retry_at timestamptz NOT NULL DEFAULT now(),
    last_error_code text NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.outbox_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    aggregate_type text NOT NULL,
    aggregate_id uuid NOT NULL,
    event_type text NOT NULL,
    schema_version integer NOT NULL DEFAULT 1,
    correlation_id uuid NOT NULL,
    causation_id uuid NULL,
    actor_kind text NOT NULL CHECK (
        actor_kind IN ('citizen', 'officer', 'supervisor', 'agent', 'system')
    ),
    actor_id text NOT NULL,
    safe_payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    idempotency_key text NOT NULL UNIQUE,
    delivery_status text NOT NULL DEFAULT 'PENDING' CHECK (
        delivery_status IN ('PENDING', 'PUBLISHED', 'FAILED')
    ),
    published_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.audit_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NULL REFERENCES app.grievances(id) ON DELETE SET NULL,
    actor_user_id uuid NULL REFERENCES app.user_profiles(id),
    actor_kind text NOT NULL CHECK (
        actor_kind IN ('citizen', 'officer', 'supervisor', 'agent', 'system')
    ),
    action text NOT NULL,
    target_table text NOT NULL,
    target_id text NOT NULL,
    policy_version text NULL,
    outcome text NOT NULL,
    safe_metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
    occurred_at timestamptz NOT NULL DEFAULT now()
);

-- Persistent IN-APP ONLY notifications (must NEVER hold sensitive complaint text or exact GPS)
CREATE TABLE IF NOT EXISTS app.notifications (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    recipient_user_id uuid NOT NULL REFERENCES app.user_profiles(id) ON DELETE CASCADE,
    grievance_id uuid NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    notification_type text NOT NULL,
    template_key text NOT NULL,
    safe_message text NOT NULL CHECK (char_length(btrim(safe_message)) BETWEEN 1 AND 1000),
    read_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    idempotency_key text NOT NULL UNIQUE
);
