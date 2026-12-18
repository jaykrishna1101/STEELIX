-- Migration: SLA Escalations (O10), Operational Timeline Replay (V10), and Open311 Adapter (I1)

-- 1. O10 Automatic SLA Escalations
CREATE TABLE IF NOT EXISTS app.sla_escalations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    escalation_tier text NOT NULL CHECK (escalation_tier IN ('L1_WARNING', 'L2_OVERDUE', 'L2_CRITICAL_ACK')),
    trigger_kind text NOT NULL,
    target_supervisor_id uuid REFERENCES app.user_profiles(id),
    notification_id uuid REFERENCES app.notifications(id),
    idempotency_key text NOT NULL UNIQUE,
    acknowledged_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE app.sla_escalations ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.sla_escalations FORCE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE app.sla_escalations FROM PUBLIC;
GRANT SELECT ON TABLE app.sla_escalations TO authenticated;

DROP POLICY IF EXISTS sla_escalations_staff_select ON app.sla_escalations;
CREATE POLICY sla_escalations_staff_select ON app.sla_escalations
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM app.grievances g
            WHERE g.id = app.sla_escalations.grievance_id
        )
    );

CREATE OR REPLACE FUNCTION app.emit_sla_escalation(
    p_grievance_id uuid,
    p_tier text,
    p_trigger_kind text,
    p_supervisor_id uuid,
    p_safe_message text,
    p_idempotency_key text
)
RETURNS TABLE (
    escalation_id uuid,
    notification_id uuid,
    already_existed boolean
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = app, public
AS $$
DECLARE
    v_esc_id uuid;
    v_notif_id uuid;
BEGIN
    SELECT e.id, e.notification_id
    INTO v_esc_id, v_notif_id
    FROM app.sla_escalations e
    WHERE e.idempotency_key = p_idempotency_key;

    IF FOUND THEN
        RETURN QUERY SELECT v_esc_id, v_notif_id, true;
        RETURN;
    END IF;

    IF p_supervisor_id IS NOT NULL THEN
        INSERT INTO app.notifications (
            recipient_user_id,
            grievance_id,
            notification_type,
            template_key,
            safe_message,
            idempotency_key
        )
        VALUES (
            p_supervisor_id,
            p_grievance_id,
            'SLA_ESCALATION',
            'sla.escalation.' || lower(p_tier),
            p_safe_message,
            p_idempotency_key
        )
        ON CONFLICT (idempotency_key) DO NOTHING
        RETURNING id INTO v_notif_id;
    END IF;

    INSERT INTO app.sla_escalations (
        grievance_id,
        escalation_tier,
        trigger_kind,
        target_supervisor_id,
        notification_id,
        idempotency_key
    )
    VALUES (
        p_grievance_id,
        p_tier,
        p_trigger_kind,
        p_supervisor_id,
        v_notif_id,
        p_idempotency_key
    )
    ON CONFLICT (idempotency_key) DO NOTHING
    RETURNING id INTO v_esc_id;

    RETURN QUERY SELECT v_esc_id, v_notif_id, (v_esc_id IS NULL);
END;
$$;

REVOKE ALL ON FUNCTION app.emit_sla_escalation(uuid, text, text, uuid, text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.emit_sla_escalation(uuid, text, text, uuid, text, text) TO authenticated;

-- 2. V10 Operational Timeline Snapshots
CREATE TABLE IF NOT EXISTS app.operational_timeline_snapshots (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    snapshot_timestamp timestamptz NOT NULL,
    reconstructed_state jsonb NOT NULL,
    generated_by_user_id uuid NOT NULL REFERENCES app.user_profiles(id),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_operational_snapshots_grievance
    ON app.operational_timeline_snapshots (grievance_id, snapshot_timestamp DESC);

REVOKE ALL ON TABLE app.operational_timeline_snapshots FROM PUBLIC;
GRANT SELECT, INSERT ON TABLE app.operational_timeline_snapshots TO authenticated;
ALTER TABLE app.operational_timeline_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.operational_timeline_snapshots FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS operational_snapshots_staff ON app.operational_timeline_snapshots;
CREATE POLICY operational_snapshots_staff ON app.operational_timeline_snapshots
    FOR ALL TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
        )
    )
    WITH CHECK (
        generated_by_user_id = app.current_actor_id()
        AND EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
        )
    );

-- 3. I1 Open311 GeoReport v2 Adapter Tables
CREATE TABLE IF NOT EXISTS app.open311_services (
    service_code text PRIMARY KEY,
    service_name text NOT NULL,
    description text NOT NULL,
    metadata boolean NOT NULL DEFAULT false,
    category_id text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.open311_delivery_audit (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    service_request_id text NOT NULL,
    direction text NOT NULL CHECK (direction IN ('INBOUND', 'OUTBOUND')),
    endpoint text NOT NULL,
    payload jsonb NOT NULL,
    status_code int NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_open311_audit_request
    ON app.open311_delivery_audit (service_request_id);

REVOKE ALL ON TABLE app.open311_services FROM PUBLIC;
REVOKE ALL ON TABLE app.open311_delivery_audit FROM PUBLIC;
GRANT SELECT, INSERT ON TABLE app.open311_services TO authenticated;
GRANT SELECT, INSERT ON TABLE app.open311_delivery_audit TO authenticated;

ALTER TABLE app.open311_services ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.open311_services FORCE ROW LEVEL SECURITY;
ALTER TABLE app.open311_delivery_audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.open311_delivery_audit FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS open311_services_read ON app.open311_services;
CREATE POLICY open311_services_read ON app.open311_services
    FOR SELECT TO authenticated USING (app.current_actor_id() IS NOT NULL);

DROP POLICY IF EXISTS open311_services_staff_insert ON app.open311_services;
CREATE POLICY open311_services_staff_insert ON app.open311_services
    FOR INSERT TO authenticated
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
        )
    );

DROP POLICY IF EXISTS open311_audit_staff ON app.open311_delivery_audit;
CREATE POLICY open311_audit_staff ON app.open311_delivery_audit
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
