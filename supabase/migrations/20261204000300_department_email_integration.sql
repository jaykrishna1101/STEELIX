-- Phase 5: Department Gmail OAuth Integration, Inbound Staging, Citizen Claim, and Reconciled Outbound Replies

-- -----------------------------------------------------------------------------
-- 1. Department Mailbox Connections (Non-secret metadata & Gmail sync cursors)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app.department_mailbox_connections (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    department_id uuid NOT NULL UNIQUE REFERENCES app.departments(id) ON DELETE RESTRICT,
    department_agent_id uuid NULL REFERENCES app.department_agents(id) ON DELETE SET NULL,
    connector_binding_id uuid NULL REFERENCES app.agent_connector_bindings(id) ON DELETE SET NULL,
    provider text NOT NULL DEFAULT 'gmail_oauth' CHECK (provider IN ('gmail_oauth')),
    email_address text NULL,
    oauth_scopes text[] NOT NULL DEFAULT ARRAY[]::text[],
    secret_ref text NOT NULL,
    status text NOT NULL DEFAULT 'pending_oauth' CHECK (
        status IN ('pending_oauth', 'connected', 'revoked', 'error', 'disconnected')
    ),
    history_id text NULL,
    watch_expiration timestamptz NULL,
    watch_resource_id text NULL,
    last_sync_at timestamptz NULL,
    last_sync_error text NULL,
    connected_by_user_id uuid NULL REFERENCES auth.users(id) ON DELETE SET NULL,
    connected_at timestamptz NULL,
    revoked_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_dept_mailbox_connections_email
    ON app.department_mailbox_connections (lower(email_address))
    WHERE email_address IS NOT NULL;

DROP TRIGGER IF EXISTS trg_department_mailbox_connections_touch ON app.department_mailbox_connections;
CREATE TRIGGER trg_department_mailbox_connections_touch
    BEFORE UPDATE ON app.department_mailbox_connections
    FOR EACH ROW
    EXECUTE FUNCTION app.touch_department_ai_updated_at();

-- -----------------------------------------------------------------------------
-- 2. Server-Only Encrypted OAuth Token Storage (Zero JWT / PostgREST access)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app.department_mailbox_secrets (
    mailbox_connection_id uuid PRIMARY KEY
        REFERENCES app.department_mailbox_connections(id) ON DELETE CASCADE,
    sealed_token_bundle text NOT NULL,
    key_version text NOT NULL DEFAULT 'v1',
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.department_mailbox_oauth_states (
    state_hash text PRIMARY KEY,
    mailbox_connection_id uuid NOT NULL
        REFERENCES app.department_mailbox_connections(id) ON DELETE CASCADE,
    department_id uuid NOT NULL REFERENCES app.departments(id) ON DELETE CASCADE,
    initiated_by_user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    code_verifier_sealed text NULL,
    expires_at timestamptz NOT NULL,
    consumed_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

REVOKE ALL ON TABLE app.department_mailbox_secrets FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE app.department_mailbox_oauth_states FROM PUBLIC, anon, authenticated;

-- -----------------------------------------------------------------------------
-- 3. Staged Incoming Email Intake Items & Validated Attachments
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app.department_email_intake_items (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    mailbox_connection_id uuid NOT NULL
        REFERENCES app.department_mailbox_connections(id) ON DELETE CASCADE,
    department_id uuid NOT NULL REFERENCES app.departments(id) ON DELETE RESTRICT,
    provider_message_id text NOT NULL,
    provider_thread_id text NULL,
    rfc822_message_id text NULL,
    in_reply_to text NULL,
    sender_email text NOT NULL,
    sender_name text NULL,
    reply_to_email text NULL,
    subject text NOT NULL DEFAULT '',
    raw_body_sanitized text NOT NULL DEFAULT '',
    safe_summary text NULL,
    privacy_risk text NOT NULL DEFAULT 'NONE' CHECK (privacy_risk IN ('NONE', 'LOW', 'HIGH')),
    is_complaint boolean NULL,
    is_auto_reply boolean NOT NULL DEFAULT false,
    auto_reply_reason text NULL,
    is_spoof_suspect boolean NOT NULL DEFAULT false,
    auth_results_summary text NULL,
    processing_status text NOT NULL DEFAULT 'STAGED' CHECK (
        processing_status IN (
            'STAGED',
            'TRIAGED',
            'AWAITING_CLAIM',
            'NEEDS_IDENTITY_REVIEW',
            'CONVERTED_TO_GRIEVANCE',
            'IGNORED_AUTO_REPLY',
            'NON_COMPLAINT',
            'FAILED_PROVIDER',
            'FAILED_ATTACHMENT'
        )
    ),
    identity_status text NOT NULL DEFAULT 'UNCLAIMED' CHECK (
        identity_status IN (
            'UNCLAIMED',
            'CLAIM_TOKEN_ISSUED',
            'VERIFIED_OWNER',
            'OFFICER_REVIEW_REQUIRED'
        )
    ),
    claim_token_hash text NULL,
    claim_expires_at timestamptz NULL,
    claimed_by_user_id uuid NULL REFERENCES app.user_profiles(id) ON DELETE SET NULL,
    claimed_at timestamptz NULL,
    grievance_id uuid NULL REFERENCES app.grievances(id) ON DELETE SET NULL,
    triage_run_id uuid NULL REFERENCES app.grievance_triage_runs(id) ON DELETE SET NULL,
    work_item_id uuid NULL REFERENCES app.department_ai_work_items(id) ON DELETE SET NULL,
    classification_preview jsonb NULL,
    error_code text NULL,
    error_detail text NULL,
    received_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_department_email_intake_provider_msg
        UNIQUE (mailbox_connection_id, provider_message_id)
);

CREATE INDEX IF NOT EXISTS idx_dept_email_intake_dept_status
    ON app.department_email_intake_items (department_id, processing_status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_dept_email_intake_claim_hash
    ON app.department_email_intake_items (claim_token_hash)
    WHERE claim_token_hash IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_dept_email_intake_thread
    ON app.department_email_intake_items (mailbox_connection_id, provider_thread_id);

DROP TRIGGER IF EXISTS trg_department_email_intake_items_touch ON app.department_email_intake_items;
CREATE TRIGGER trg_department_email_intake_items_touch
    BEFORE UPDATE ON app.department_email_intake_items
    FOR EACH ROW
    EXECUTE FUNCTION app.touch_department_ai_updated_at();

CREATE TABLE IF NOT EXISTS app.department_email_intake_attachments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    intake_item_id uuid NOT NULL
        REFERENCES app.department_email_intake_items(id) ON DELETE CASCADE,
    provider_attachment_id text NULL,
    filename text NOT NULL,
    declared_mime_type text NULL,
    verified_mime_type text NULL,
    size_bytes bigint NOT NULL DEFAULT 0 CHECK (size_bytes >= 0),
    sha256 text NULL,
    exif_stripped boolean NOT NULL DEFAULT false,
    storage_object_key text NULL,
    validation_status text NOT NULL CHECK (
        validation_status IN ('VALIDATED', 'REJECTED', 'FAILED_FETCH')
    ),
    rejection_reason text NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_dept_email_intake_attachments_item
    ON app.department_email_intake_attachments (intake_item_id);

-- -----------------------------------------------------------------------------
-- 4. Outbound Department Email Replies & Single-Send Reconciliation Ledger
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app.department_email_outbound (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    mailbox_connection_id uuid NOT NULL
        REFERENCES app.department_mailbox_connections(id) ON DELETE RESTRICT,
    department_id uuid NOT NULL REFERENCES app.departments(id) ON DELETE RESTRICT,
    grievance_id uuid NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    intake_item_id uuid NULL REFERENCES app.department_email_intake_items(id) ON DELETE SET NULL,
    approval_id uuid NULL REFERENCES app.ai_action_approvals(id) ON DELETE SET NULL,
    recipient_email text NOT NULL,
    subject text NOT NULL,
    body_text text NOT NULL,
    in_reply_to text NULL,
    references_header text NULL,
    provider_thread_id text NULL,
    rfc822_message_id text NOT NULL UNIQUE,
    provider_message_id text NULL,
    idempotency_key text NOT NULL UNIQUE,
    send_status text NOT NULL DEFAULT 'DRAFT' CHECK (
        send_status IN (
            'DRAFT',
            'PENDING_APPROVAL',
            'APPROVED',
            'SENDING',
            'SENT',
            'UNCERTAIN',
            'FAILED',
            'RECONCILED_ALREADY_SENT',
            'REJECTED'
        )
    ),
    error_code text NULL,
    error_detail text NULL,
    created_by_user_id uuid NULL REFERENCES auth.users(id) ON DELETE SET NULL,
    sent_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_dept_email_outbound_dept_status
    ON app.department_email_outbound (department_id, send_status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_dept_email_outbound_grievance
    ON app.department_email_outbound (grievance_id, created_at DESC);

DROP TRIGGER IF EXISTS trg_department_email_outbound_touch ON app.department_email_outbound;
CREATE TRIGGER trg_department_email_outbound_touch
    BEFORE UPDATE ON app.department_email_outbound
    FOR EACH ROW
    EXECUTE FUNCTION app.touch_department_ai_updated_at();

-- -----------------------------------------------------------------------------
-- 5. Extend Phase 4 Approvals to support SEND_DEPARTMENT_EMAIL
-- -----------------------------------------------------------------------------
DO $$
DECLARE
    v_con text;
BEGIN
    SELECT c.conname INTO v_con
    FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE n.nspname = 'app'
      AND t.relname = 'ai_action_approvals'
      AND c.contype = 'c'
      AND pg_get_constraintdef(c.oid) LIKE '%DRAFT_CITIZEN_REPLY%';
    IF v_con IS NOT NULL THEN
        EXECUTE format('ALTER TABLE app.ai_action_approvals DROP CONSTRAINT %I', v_con);
    END IF;
END $$;

ALTER TABLE app.ai_action_approvals
    ADD CONSTRAINT ai_action_approvals_action_type_check CHECK (
        action_type IN (
            'PROPOSE_STATUS_TRANSITION',
            'PROPOSE_ASSIGNMENT',
            'DRAFT_CITIZEN_REPLY',
            'VERIFY_RESOLUTION',
            'CROSS_DEPT_DELEGATION',
            'SEND_DEPARTMENT_EMAIL'
        )
    );

-- -----------------------------------------------------------------------------
-- 6. Strict RLS Policies (Department staff & platform admins only; zero token leak)
-- -----------------------------------------------------------------------------
REVOKE ALL ON TABLE app.department_mailbox_connections FROM PUBLIC, anon;
REVOKE ALL ON TABLE app.department_email_intake_items FROM PUBLIC, anon;
REVOKE ALL ON TABLE app.department_email_intake_attachments FROM PUBLIC, anon;
REVOKE ALL ON TABLE app.department_email_outbound FROM PUBLIC, anon;

GRANT SELECT (
    id, department_id, department_agent_id, connector_binding_id, provider,
    email_address, oauth_scopes, secret_ref, status, history_id,
    watch_expiration, watch_resource_id, last_sync_at, last_sync_error,
    connected_by_user_id, connected_at, revoked_at, created_at, updated_at
) ON TABLE app.department_mailbox_connections TO authenticated;

GRANT SELECT (
    id, mailbox_connection_id, department_id, provider_message_id, provider_thread_id,
    rfc822_message_id, in_reply_to, sender_email, sender_name, reply_to_email,
    subject, raw_body_sanitized, safe_summary, privacy_risk, is_complaint,
    is_auto_reply, auto_reply_reason, is_spoof_suspect, auth_results_summary,
    processing_status, identity_status, claim_expires_at, claimed_by_user_id,
    claimed_at, grievance_id, triage_run_id, work_item_id, classification_preview,
    error_code, error_detail, received_at, created_at, updated_at
) ON TABLE app.department_email_intake_items TO authenticated;

GRANT SELECT ON TABLE app.department_email_intake_attachments TO authenticated;
GRANT SELECT ON TABLE app.department_email_outbound TO authenticated;

ALTER TABLE app.department_mailbox_connections ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_mailbox_connections FORCE ROW LEVEL SECURITY;
ALTER TABLE app.department_email_intake_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_email_intake_items FORCE ROW LEVEL SECURITY;
ALTER TABLE app.department_email_intake_attachments ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_email_intake_attachments FORCE ROW LEVEL SECURITY;
ALTER TABLE app.department_email_outbound ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_email_outbound FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS dept_mailbox_connections_staff_select ON app.department_mailbox_connections;
CREATE POLICY dept_mailbox_connections_staff_select ON app.department_mailbox_connections
    FOR SELECT TO authenticated
    USING (
        app.is_platform_admin(app.current_actor_id())
        OR EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('officer', 'supervisor', 'admin')
              AND sa.department_id = app.department_mailbox_connections.department_id
        )
    );

DROP POLICY IF EXISTS dept_email_intake_staff_select ON app.department_email_intake_items;
CREATE POLICY dept_email_intake_staff_select ON app.department_email_intake_items
    FOR SELECT TO authenticated
    USING (
        app.is_platform_admin(app.current_actor_id())
        OR claimed_by_user_id = app.current_actor_id()
        OR EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('officer', 'supervisor', 'admin')
              AND sa.department_id = app.department_email_intake_items.department_id
        )
    );

DROP POLICY IF EXISTS dept_email_intake_attachments_staff_select ON app.department_email_intake_attachments;
CREATE POLICY dept_email_intake_attachments_staff_select ON app.department_email_intake_attachments
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.department_email_intake_items i
            WHERE i.id = app.department_email_intake_attachments.intake_item_id
              AND (
                  app.is_platform_admin(app.current_actor_id())
                  OR i.claimed_by_user_id = app.current_actor_id()
                  OR EXISTS (
                      SELECT 1 FROM app.staff_assignments sa
                      WHERE sa.user_id = app.current_actor_id()
                        AND sa.is_active = true
                        AND sa.role IN ('officer', 'supervisor', 'admin')
                        AND sa.department_id = i.department_id
                  )
              )
        )
    );

DROP POLICY IF EXISTS dept_email_outbound_staff_select ON app.department_email_outbound;
CREATE POLICY dept_email_outbound_staff_select ON app.department_email_outbound
    FOR SELECT TO authenticated
    USING (
        app.is_platform_admin(app.current_actor_id())
        OR EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('officer', 'supervisor', 'admin')
              AND sa.department_id = app.department_email_outbound.department_id
        )
    );

-- -----------------------------------------------------------------------------
-- 7. Authenticated Citizen Claim Verification RPC (Requires signed-in user + single-use token)
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION app.verify_email_intake_claim_token(
    p_claim_token_hash text
)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_item app.department_email_intake_items%ROWTYPE;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated citizen login is required to claim an email intake.'
            USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_item
    FROM app.department_email_intake_items i
    WHERE i.claim_token_hash = p_claim_token_hash
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Invalid or unknown email claim token.' USING ERRCODE = 'P0002';
    END IF;

    IF v_item.claimed_by_user_id IS NOT NULL OR v_item.identity_status = 'VERIFIED_OWNER' THEN
        RAISE EXCEPTION 'This email complaint has already been claimed.' USING ERRCODE = '40001';
    END IF;

    IF v_item.claim_expires_at IS NOT NULL AND v_item.claim_expires_at < now() THEN
        RAISE EXCEPTION 'This email claim token has expired.' USING ERRCODE = '40001';
    END IF;

    UPDATE app.department_email_intake_items
    SET claimed_by_user_id = v_actor_id,
        claimed_at = now(),
        identity_status = 'VERIFIED_OWNER',
        claim_token_hash = NULL,
        updated_at = now()
    WHERE id = v_item.id;

    RETURN v_item.id;
END;
$$;

REVOKE ALL ON FUNCTION app.verify_email_intake_claim_token(text) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.verify_email_intake_claim_token(text) TO authenticated;
