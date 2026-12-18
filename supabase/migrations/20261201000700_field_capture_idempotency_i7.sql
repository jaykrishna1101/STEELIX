-- Migration: I7 Offline Field-Staff Capture Idempotency & Conflict Resolution
-- Derived directly from backend/app/services/field_capture_service.py

CREATE TABLE IF NOT EXISTS app.field_capture_idempotency (
    idempotency_key text PRIMARY KEY,
    actor_user_id uuid NOT NULL REFERENCES app.user_profiles(id) ON DELETE CASCADE,
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    tracking_ref text NOT NULL,
    payload_sha256 text NOT NULL CHECK (payload_sha256 ~ '^[0-9a-f]{64}$'),
    server_version integer NOT NULL CHECK (server_version >= 1),
    client_captured_at timestamptz NOT NULL,
    server_accepted_at timestamptz NOT NULL DEFAULT now(),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_field_capture_idempotency_actor_grievance
    ON app.field_capture_idempotency (actor_user_id, grievance_id);

REVOKE ALL ON TABLE app.field_capture_idempotency FROM PUBLIC;
REVOKE ALL ON TABLE app.field_capture_idempotency FROM anon;
GRANT SELECT, INSERT, UPDATE ON TABLE app.field_capture_idempotency TO authenticated;

ALTER TABLE app.field_capture_idempotency ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.field_capture_idempotency FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS field_capture_idempotency_actor_select ON app.field_capture_idempotency;
CREATE POLICY field_capture_idempotency_actor_select ON app.field_capture_idempotency
    FOR SELECT TO authenticated
    USING (actor_user_id = app.current_actor_id());

DROP POLICY IF EXISTS field_capture_idempotency_actor_insert ON app.field_capture_idempotency;
CREATE POLICY field_capture_idempotency_actor_insert ON app.field_capture_idempotency
    FOR INSERT TO authenticated
    WITH CHECK (
        actor_user_id = app.current_actor_id()
        AND EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
        )
    );

DROP POLICY IF EXISTS field_capture_idempotency_actor_update ON app.field_capture_idempotency;
CREATE POLICY field_capture_idempotency_actor_update ON app.field_capture_idempotency
    FOR UPDATE TO authenticated
    USING (actor_user_id = app.current_actor_id())
    WITH CHECK (actor_user_id = app.current_actor_id());

-- Support OVERWRITE_WITH_CLIENT conflict resolution in field_capture_service.py
-- Narrow column-level UPDATE grant + RLS policy strictly scoped to the capturing staff actor.
GRANT UPDATE (title, public_summary, broad_locality, version) ON TABLE app.grievances TO authenticated;

DROP POLICY IF EXISTS grievances_field_capture_owner_update ON app.grievances;
CREATE POLICY grievances_field_capture_owner_update ON app.grievances
    FOR UPDATE TO authenticated
    USING (
        citizen_user_id = app.current_actor_id()
        AND EXISTS (
            SELECT 1 FROM app.field_capture_idempotency fci
            WHERE fci.grievance_id = app.grievances.id
              AND fci.actor_user_id = app.current_actor_id()
        )
    )
    WITH CHECK (
        citizen_user_id = app.current_actor_id()
        AND EXISTS (
            SELECT 1 FROM app.field_capture_idempotency fci
            WHERE fci.grievance_id = app.grievances.id
              AND fci.actor_user_id = app.current_actor_id()
        )
    );
