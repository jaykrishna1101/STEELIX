-- Migration C8: Grievance Citizen-Department Communication & Private Internal Notes
-- NOTE: Unapplied local migration artifact for database owner review & execution.
-- Builds on 0004 (app.user_profiles, app.staff_assignments), 0005 (app.grievances),
-- and 0008 (app.current_actor_id(), strict default-deny grants & RLS).

-- =============================================================================
-- 1. Citizen-Visible Conversation Thread Table
-- =============================================================================
CREATE TABLE IF NOT EXISTS app.grievance_messages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    sender_user_id uuid NULL REFERENCES app.user_profiles(id),
    sender_type text NOT NULL CHECK (
        sender_type IN ('CITIZEN', 'DEPARTMENT_OFFICER', 'SYSTEM')
    ),
    message_kind text NOT NULL DEFAULT 'REPLY' CHECK (
        message_kind IN ('REPLY', 'INFO_REQUEST', 'CLARIFICATION', 'STATUS_NOTE')
    ),
    department_id uuid NULL REFERENCES app.departments(id),
    message_body text NOT NULL CHECK (
        char_length(btrim(message_body)) BETWEEN 1 AND 2000
    ),
    read_by_citizen_at timestamptz NULL,
    read_by_department_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT chk_grievance_message_sender_actor CHECK (
        sender_type = 'SYSTEM' OR sender_user_id IS NOT NULL
    ),
    CONSTRAINT chk_grievance_message_citizen_kind CHECK (
        sender_type <> 'CITIZEN' OR message_kind IN ('REPLY', 'CLARIFICATION')
    ),
    CONSTRAINT chk_grievance_message_dept_kind CHECK (
        sender_type <> 'DEPARTMENT_OFFICER' OR message_kind IN ('REPLY', 'INFO_REQUEST', 'CLARIFICATION')
    )
);

-- =============================================================================
-- 2. Private Staff Internal Notes Table (Isolated from Citizens)
-- =============================================================================
CREATE TABLE IF NOT EXISTS app.grievance_internal_notes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    author_user_id uuid NOT NULL REFERENCES app.user_profiles(id),
    author_role text NOT NULL CHECK (
        author_role IN ('officer', 'supervisor', 'admin')
    ),
    note_body text NOT NULL CHECK (
        char_length(btrim(note_body)) BETWEEN 1 AND 4000
    ),
    created_at timestamptz NOT NULL DEFAULT now()
);

-- =============================================================================
-- 3. Immutability Trigger for History Preservation
-- =============================================================================
CREATE OR REPLACE FUNCTION app.enforce_grievance_message_immutability()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    IF new.id IS DISTINCT FROM old.id
       OR new.grievance_id IS DISTINCT FROM old.grievance_id
       OR new.sender_user_id IS DISTINCT FROM old.sender_user_id
       OR new.sender_type IS DISTINCT FROM old.sender_type
       OR new.message_kind IS DISTINCT FROM old.message_kind
       OR new.department_id IS DISTINCT FROM old.department_id
       OR new.message_body IS DISTINCT FROM old.message_body
       OR new.created_at IS DISTINCT FROM old.created_at
    THEN
        RAISE EXCEPTION 'Grievance conversation messages are append-only and cannot be edited.';
    END IF;

    -- Preserve initial read timestamps once recorded.
    IF old.read_by_citizen_at IS NOT NULL AND new.read_by_citizen_at IS DISTINCT FROM old.read_by_citizen_at THEN
        new.read_by_citizen_at := old.read_by_citizen_at;
    END IF;
    IF old.read_by_department_at IS NOT NULL AND new.read_by_department_at IS DISTINCT FROM old.read_by_department_at THEN
        new.read_by_department_at := old.read_by_department_at;
    END IF;

    RETURN new;
END;
$$;

DROP TRIGGER IF EXISTS trg_grievance_message_immutable ON app.grievance_messages;
CREATE TRIGGER trg_grievance_message_immutable
    BEFORE UPDATE ON app.grievance_messages
    FOR EACH ROW
    EXECUTE FUNCTION app.enforce_grievance_message_immutability();

-- =============================================================================
-- 4. Chronological & Unread Query Indexes
-- =============================================================================
CREATE INDEX IF NOT EXISTS idx_grievance_messages_thread_order
    ON app.grievance_messages (grievance_id, created_at ASC, id ASC);

CREATE INDEX IF NOT EXISTS idx_grievance_messages_unread_citizen
    ON app.grievance_messages (grievance_id, created_at ASC)
    WHERE read_by_citizen_at IS NULL AND sender_type <> 'CITIZEN';

CREATE INDEX IF NOT EXISTS idx_grievance_messages_unread_dept
    ON app.grievance_messages (grievance_id, created_at ASC)
    WHERE read_by_department_at IS NULL AND sender_type = 'CITIZEN';

CREATE INDEX IF NOT EXISTS idx_grievance_internal_notes_thread_order
    ON app.grievance_internal_notes (grievance_id, created_at ASC, id ASC);

-- =============================================================================
-- 5. Least-Privilege Grants (Default-Deny)
-- =============================================================================
REVOKE ALL ON TABLE app.grievance_messages FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE app.grievance_internal_notes FROM PUBLIC, anon, authenticated;

GRANT SELECT, INSERT ON TABLE app.grievance_messages TO authenticated;
GRANT UPDATE (read_by_citizen_at, read_by_department_at) ON TABLE app.grievance_messages TO authenticated;

GRANT SELECT, INSERT ON TABLE app.grievance_internal_notes TO authenticated;

-- =============================================================================
-- 6. Row-Level Security Policies
-- =============================================================================
ALTER TABLE app.grievance_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_internal_notes ENABLE ROW LEVEL SECURITY;

-- Citizen owner, assigned/scoped department officer, or non-sensitive supervisor can read thread.
CREATE POLICY grievance_messages_select ON app.grievance_messages
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM app.grievances g
            WHERE g.id = app.grievance_messages.grievance_id
              AND (
                  g.citizen_user_id = app.current_actor_id()
                  OR EXISTS (
                      SELECT 1
                      FROM app.staff_assignments sa
                      WHERE sa.user_id = app.current_actor_id()
                        AND sa.is_active = true
                        AND g.department_id IS NOT NULL
                        AND sa.department_id = g.department_id
                        AND (
                            (
                                sa.role = 'officer'
                                AND (
                                    g.assigned_officer_id = sa.user_id
                                    OR (
                                        g.is_sensitive = false
                                        AND sa.jurisdiction_id IS NOT NULL
                                        AND g.jurisdiction_id = sa.jurisdiction_id
                                    )
                                )
                            )
                            OR (
                                sa.role = 'supervisor'
                                AND g.is_sensitive = false
                                AND (
                                    sa.jurisdiction_id IS NULL
                                    OR g.jurisdiction_id = sa.jurisdiction_id
                                )
                            )
                        )
                  )
              )
        )
    );

-- Citizens may only insert CITIZEN replies/clarifications on grievances they own.
CREATE POLICY grievance_messages_citizen_insert ON app.grievance_messages
    FOR INSERT TO authenticated
    WITH CHECK (
        sender_type = 'CITIZEN'
        AND sender_user_id = app.current_actor_id()
        AND message_kind IN ('REPLY', 'CLARIFICATION')
        AND department_id IS NULL
        AND EXISTS (
            SELECT 1
            FROM app.grievances g
            WHERE g.id = app.grievance_messages.grievance_id
              AND g.citizen_user_id = app.current_actor_id()
        )
    );

-- Department officers may only insert DEPARTMENT_OFFICER messages on grievances within verified scope.
CREATE POLICY grievance_messages_officer_insert ON app.grievance_messages
    FOR INSERT TO authenticated
    WITH CHECK (
        sender_type = 'DEPARTMENT_OFFICER'
        AND sender_user_id = app.current_actor_id()
        AND message_kind IN ('REPLY', 'INFO_REQUEST', 'CLARIFICATION')
        AND EXISTS (
            SELECT 1
            FROM app.grievances g
            JOIN app.staff_assignments sa
              ON sa.user_id = app.current_actor_id()
            WHERE g.id = app.grievance_messages.grievance_id
              AND sa.is_active = true
              AND sa.role = 'officer'
              AND g.department_id IS NOT NULL
              AND sa.department_id = g.department_id
              AND (
                  app.grievance_messages.department_id IS NULL
                  OR app.grievance_messages.department_id = g.department_id
              )
              AND (
                  g.assigned_officer_id = sa.user_id
                  OR (
                      g.is_sensitive = false
                      AND sa.jurisdiction_id IS NOT NULL
                      AND g.jurisdiction_id = sa.jurisdiction_id
                  )
              )
        )
    );

-- Citizen can mark incoming department/system messages on their own grievance as read.
CREATE POLICY grievance_messages_citizen_mark_read ON app.grievance_messages
    FOR UPDATE TO authenticated
    USING (
        sender_type <> 'CITIZEN'
        AND EXISTS (
            SELECT 1
            FROM app.grievances g
            WHERE g.id = app.grievance_messages.grievance_id
              AND g.citizen_user_id = app.current_actor_id()
        )
    )
    WITH CHECK (
        sender_type <> 'CITIZEN'
        AND EXISTS (
            SELECT 1
            FROM app.grievances g
            WHERE g.id = app.grievance_messages.grievance_id
              AND g.citizen_user_id = app.current_actor_id()
        )
    );

-- Authorized officer can mark incoming citizen messages as read by department.
CREATE POLICY grievance_messages_officer_mark_read ON app.grievance_messages
    FOR UPDATE TO authenticated
    USING (
        sender_type = 'CITIZEN'
        AND EXISTS (
            SELECT 1
            FROM app.grievances g
            JOIN app.staff_assignments sa
              ON sa.user_id = app.current_actor_id()
            WHERE g.id = app.grievance_messages.grievance_id
              AND sa.is_active = true
              AND sa.role = 'officer'
              AND g.department_id IS NOT NULL
              AND sa.department_id = g.department_id
              AND (
                  g.assigned_officer_id = sa.user_id
                  OR (
                      g.is_sensitive = false
                      AND sa.jurisdiction_id IS NOT NULL
                      AND g.jurisdiction_id = sa.jurisdiction_id
                  )
              )
        )
    )
    WITH CHECK (
        sender_type = 'CITIZEN'
        AND EXISTS (
            SELECT 1
            FROM app.grievances g
            JOIN app.staff_assignments sa
              ON sa.user_id = app.current_actor_id()
            WHERE g.id = app.grievance_messages.grievance_id
              AND sa.is_active = true
              AND sa.role = 'officer'
              AND g.department_id IS NOT NULL
              AND sa.department_id = g.department_id
        )
    );

-- Internal notes are NEVER visible to ordinary citizens (strict staff_assignments check only).
CREATE POLICY grievance_internal_notes_staff_select ON app.grievance_internal_notes
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM app.grievances g
            JOIN app.staff_assignments sa
              ON sa.user_id = app.current_actor_id()
            WHERE g.id = app.grievance_internal_notes.grievance_id
              AND sa.is_active = true
              AND g.department_id IS NOT NULL
              AND sa.department_id = g.department_id
              AND (
                  (
                      sa.role = 'officer'
                      AND (
                          g.assigned_officer_id = sa.user_id
                          OR (
                              g.is_sensitive = false
                              AND sa.jurisdiction_id IS NOT NULL
                              AND g.jurisdiction_id = sa.jurisdiction_id
                          )
                      )
                  )
                  OR (
                      sa.role = 'supervisor'
                      AND g.is_sensitive = false
                      AND (
                          sa.jurisdiction_id IS NULL
                          OR g.jurisdiction_id = sa.jurisdiction_id
                      )
                  )
              )
        )
    );

CREATE POLICY grievance_internal_notes_staff_insert ON app.grievance_internal_notes
    FOR INSERT TO authenticated
    WITH CHECK (
        author_user_id = app.current_actor_id()
        AND EXISTS (
            SELECT 1
            FROM app.grievances g
            JOIN app.staff_assignments sa
              ON sa.user_id = app.current_actor_id()
            WHERE g.id = app.grievance_internal_notes.grievance_id
              AND sa.is_active = true
              AND sa.role = app.grievance_internal_notes.author_role
              AND sa.role IN ('officer', 'supervisor')
              AND g.department_id IS NOT NULL
              AND sa.department_id = g.department_id
              AND (
                  (
                      sa.role = 'officer'
                      AND (
                          g.assigned_officer_id = sa.user_id
                          OR (
                              g.is_sensitive = false
                              AND sa.jurisdiction_id IS NOT NULL
                              AND g.jurisdiction_id = sa.jurisdiction_id
                          )
                      )
                  )
                  OR (
                      sa.role = 'supervisor'
                      AND g.is_sensitive = false
                      AND (
                          sa.jurisdiction_id IS NULL
                          OR g.jurisdiction_id = sa.jurisdiction_id
                      )
                  )
              )
        )
    );

-- =============================================================================
-- Manual Rollback Reference (do not execute automatically in forward runs)
-- =============================================================================
-- DROP POLICY IF EXISTS grievance_internal_notes_staff_insert ON app.grievance_internal_notes;
-- DROP POLICY IF EXISTS grievance_internal_notes_staff_select ON app.grievance_internal_notes;
-- DROP POLICY IF EXISTS grievance_messages_officer_mark_read ON app.grievance_messages;
-- DROP POLICY IF EXISTS grievance_messages_citizen_mark_read ON app.grievance_messages;
-- DROP POLICY IF EXISTS grievance_messages_officer_insert ON app.grievance_messages;
-- DROP POLICY IF EXISTS grievance_messages_citizen_insert ON app.grievance_messages;
-- DROP POLICY IF EXISTS grievance_messages_select ON app.grievance_messages;
-- DROP TRIGGER IF EXISTS trg_grievance_message_immutable ON app.grievance_messages;
-- DROP FUNCTION IF EXISTS app.enforce_grievance_message_immutability();
-- DROP TABLE IF EXISTS app.grievance_internal_notes;
-- DROP TABLE IF EXISTS app.grievance_messages;
