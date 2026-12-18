-- Proposed Migration for DB Migration Steward (Developer A)
-- Ticket: LS-204 P1 — Immutable audit-event foundation & actor attribution
-- Target: Review, assign next timestamp in supabase/migrations/, and apply serially.

-- 1. Enforce engine-level immutability on app.audit_events (no UPDATE or DELETE allowed)
CREATE OR REPLACE FUNCTION app.prevent_audit_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    RAISE EXCEPTION 'app.audit_events is immutable and append-only; % is prohibited.', TG_OP
        USING ERRCODE = '42501';
END;
$$;

REVOKE ALL ON FUNCTION app.prevent_audit_mutation() FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        EXECUTE 'REVOKE ALL ON FUNCTION app.prevent_audit_mutation() FROM anon';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        EXECUTE 'REVOKE ALL ON FUNCTION app.prevent_audit_mutation() FROM authenticated';
    END IF;
END
$$;

DROP TRIGGER IF EXISTS trg_audit_events_immutable ON app.audit_events;
CREATE TRIGGER trg_audit_events_immutable
    BEFORE UPDATE OR DELETE ON app.audit_events
    FOR EACH ROW
    EXECUTE FUNCTION app.prevent_audit_mutation();

-- 2. Controlled append-only writer for authenticated API requests
-- Verifies caller identity via app.current_actor_id() and prevents actor spoofing.
CREATE OR REPLACE FUNCTION app.append_audit_event(
    p_grievance_id uuid,
    p_actor_kind text,
    p_action text,
    p_target_table text,
    p_target_id text,
    p_policy_version text DEFAULT NULL,
    p_outcome text DEFAULT 'SUCCEEDED',
    p_safe_metadata jsonb DEFAULT '{}'::jsonb
)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_event_id uuid;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required for audit events.'
            USING ERRCODE = '42501';
    END IF;

    IF p_actor_kind NOT IN ('citizen', 'officer', 'supervisor', 'agent', 'system') THEN
        RAISE EXCEPTION 'Invalid actor_kind: %', p_actor_kind
            USING ERRCODE = '22023';
    END IF;

    IF p_actor_kind = 'officer' AND NOT EXISTS (
        SELECT 1 FROM app.staff_assignments sa
        WHERE sa.user_id = v_actor_id AND sa.is_active = true AND sa.role IN ('officer', 'supervisor', 'admin')
    ) THEN
        RAISE EXCEPTION 'Caller is not authorized for officer audit attribution.'
            USING ERRCODE = '42501';
    END IF;

    IF p_actor_kind = 'supervisor' AND NOT EXISTS (
        SELECT 1 FROM app.staff_assignments sa
        WHERE sa.user_id = v_actor_id AND sa.is_active = true AND sa.role IN ('supervisor', 'admin')
    ) THEN
        RAISE EXCEPTION 'Caller is not authorized for supervisor audit attribution.'
            USING ERRCODE = '42501';
    END IF;

    IF p_grievance_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM app.grievances g
        WHERE g.id = p_grievance_id
          AND (
              g.citizen_user_id = v_actor_id
              OR g.assigned_officer_id = v_actor_id
              OR EXISTS (
                  SELECT 1 FROM app.staff_assignments sa
                  WHERE sa.user_id = v_actor_id
                    AND sa.is_active = true
                    AND sa.department_id = g.department_id
                    AND (
                        sa.jurisdiction_id IS NULL
                        OR sa.jurisdiction_id = g.jurisdiction_id
                    )
              )
          )
    ) THEN
        RAISE EXCEPTION 'Target grievance is outside caller audit scope.'
            USING ERRCODE = '42501';
    END IF;

    INSERT INTO app.audit_events (
        grievance_id,
        actor_user_id,
        actor_kind,
        action,
        target_table,
        target_id,
        policy_version,
        outcome,
        safe_metadata
    )
    VALUES (
        p_grievance_id,
        v_actor_id,
        p_actor_kind,
        btrim(p_action),
        btrim(p_target_table),
        btrim(p_target_id),
        p_policy_version,
        btrim(p_outcome),
        COALESCE(p_safe_metadata, '{}'::jsonb)
    )
    RETURNING id INTO v_event_id;

    RETURN v_event_id;
END;
$$;

REVOKE ALL ON FUNCTION app.append_audit_event(uuid, text, text, text, text, text, text, jsonb) FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        EXECUTE 'REVOKE ALL ON FUNCTION app.append_audit_event(uuid, text, text, text, text, text, text, jsonb) FROM anon';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        EXECUTE 'GRANT EXECUTE ON FUNCTION app.append_audit_event(uuid, text, text, text, text, text, text, jsonb) TO authenticated';
    END IF;
END
$$;

-- 3. Allow authenticated users to read their own non-grievance audit records (e.g. profile updates)
DROP POLICY IF EXISTS audit_events_self_actor_select ON app.audit_events;
CREATE POLICY audit_events_self_actor_select ON app.audit_events
    FOR SELECT TO authenticated
    USING (
        grievance_id IS NULL
        AND actor_user_id = app.current_actor_id()
    );

-- Rollback notes:
-- DROP POLICY IF EXISTS audit_events_self_actor_select ON app.audit_events;
-- DROP FUNCTION IF EXISTS app.append_audit_event(uuid, text, text, text, text, text, text, jsonb);
-- DROP TRIGGER IF EXISTS trg_audit_events_immutable ON app.audit_events;
-- DROP FUNCTION IF EXISTS app.prevent_audit_mutation();
