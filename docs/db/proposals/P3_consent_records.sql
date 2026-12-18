-- Proposed Migration for DB Migration Steward (Developer A)
-- Ticket: LS-205 P3 — Explicit consent record model & RLS policies
-- Target: Review, assign next timestamp in supabase/migrations/, and apply serially.

CREATE TABLE IF NOT EXISTS app.consent_records (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_user_id uuid NOT NULL REFERENCES app.user_profiles(id) ON DELETE CASCADE,
    purpose text NOT NULL CHECK (
        purpose IN (
            'GRIEVANCE_SUBMISSION_ROUTING',
            'DEVICE_GPS_LOCATION',
            'EVIDENCE_ATTACHMENT_PROCESSING',
            'NOTIFICATION_UPDATES'
        )
    ),
    consent_version text NOT NULL CHECK (char_length(btrim(consent_version)) BETWEEN 1 AND 32),
    grievance_id uuid NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    status text NOT NULL DEFAULT 'GRANTED' CHECK (status IN ('GRANTED', 'REVOKED')),
    context_note text NULL CHECK (context_note IS NULL OR char_length(context_note) <= 300),
    granted_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz NULL,
    revocation_reason text NULL CHECK (revocation_reason IS NULL OR char_length(revocation_reason) <= 300),
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT chk_consent_revoked_timestamp CHECK (
        (status = 'GRANTED' AND revoked_at IS NULL)
        OR (status = 'REVOKED' AND revoked_at IS NOT NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_consent_records_actor_purpose
    ON app.consent_records (actor_user_id, purpose, granted_at DESC);

REVOKE ALL ON TABLE app.consent_records FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        EXECUTE 'REVOKE ALL ON TABLE app.consent_records FROM anon';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        EXECUTE 'GRANT SELECT ON TABLE app.consent_records TO authenticated';
        EXECUTE 'GRANT INSERT (actor_user_id, purpose, consent_version, grievance_id, status, context_note, granted_at) ON TABLE app.consent_records TO authenticated';
        EXECUTE 'GRANT UPDATE (status, revoked_at, revocation_reason) ON TABLE app.consent_records TO authenticated';
    END IF;
END
$$;

ALTER TABLE app.consent_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.consent_records FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS consent_records_self_select ON app.consent_records;
CREATE POLICY consent_records_self_select ON app.consent_records
    FOR SELECT TO authenticated
    USING (actor_user_id = app.current_actor_id());

DROP POLICY IF EXISTS consent_records_self_insert ON app.consent_records;
CREATE POLICY consent_records_self_insert ON app.consent_records
    FOR INSERT TO authenticated
    WITH CHECK (
        actor_user_id = app.current_actor_id()
        AND status = 'GRANTED'
        AND revoked_at IS NULL
        AND (
            grievance_id IS NULL
            OR EXISTS (
                SELECT 1 FROM app.grievances g
                WHERE g.id = app.consent_records.grievance_id
                  AND g.citizen_user_id = app.current_actor_id()
            )
        )
    );

DROP POLICY IF EXISTS consent_records_self_revoke ON app.consent_records;
CREATE POLICY consent_records_self_revoke ON app.consent_records
    FOR UPDATE TO authenticated
    USING (actor_user_id = app.current_actor_id() AND status = 'GRANTED')
    WITH CHECK (
        actor_user_id = app.current_actor_id()
        AND status = 'REVOKED'
        AND revoked_at IS NOT NULL
    );

-- Rollback notes:
-- DROP POLICY IF EXISTS consent_records_self_revoke ON app.consent_records;
-- DROP POLICY IF EXISTS consent_records_self_insert ON app.consent_records;
-- DROP POLICY IF EXISTS consent_records_self_select ON app.consent_records;
-- DROP TABLE IF EXISTS app.consent_records;
