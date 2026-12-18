-- Proposal for DB Migration Steward (O10 Automatic SLA Escalation Rules)
-- Do NOT apply directly from Developer B workflow; review and fold into timestamped migration.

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
REVOKE ALL ON app.sla_escalations FROM PUBLIC;
GRANT SELECT ON app.sla_escalations TO authenticated;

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
