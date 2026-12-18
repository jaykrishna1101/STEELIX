-- Migration: I3 Email Notification Delivery Outbox & Suppression Lists
-- Distinct from app.outbox_events (domain event bus); handles email SMTP/provider dispatch,
-- exponential backoff retries, idempotency, and recipient suppression.

CREATE TABLE IF NOT EXISTS app.notification_outbox (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    recipient_email text NOT NULL,
    subject text NOT NULL,
    body_html text NOT NULL,
    body_text text NOT NULL,
    status text NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'SENT', 'FAILED', 'SUPPRESSED')),
    retry_count int NOT NULL DEFAULT 0 CHECK (retry_count >= 0),
    max_retries int NOT NULL DEFAULT 5 CHECK (max_retries > 0),
    last_error text NULL,
    idempotency_key text NOT NULL UNIQUE,
    next_retry_at timestamptz NOT NULL DEFAULT now(),
    sent_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.notification_suppressions (
    email text PRIMARY KEY,
    reason text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_notification_outbox_dispatch
    ON app.notification_outbox (status, next_retry_at)
    WHERE status = 'PENDING';

REVOKE ALL ON TABLE app.notification_outbox FROM PUBLIC;
REVOKE ALL ON TABLE app.notification_suppressions FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE ON TABLE app.notification_outbox TO authenticated;
GRANT SELECT, INSERT ON TABLE app.notification_suppressions TO authenticated;

ALTER TABLE app.notification_outbox ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.notification_outbox FORCE ROW LEVEL SECURITY;
ALTER TABLE app.notification_suppressions ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.notification_suppressions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS notification_outbox_staff ON app.notification_outbox;
CREATE POLICY notification_outbox_staff ON app.notification_outbox
    FOR ALL TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
        )
    );

DROP POLICY IF EXISTS notification_suppression_staff ON app.notification_suppressions;
CREATE POLICY notification_suppression_staff ON app.notification_suppressions
    FOR ALL TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
        )
    );
