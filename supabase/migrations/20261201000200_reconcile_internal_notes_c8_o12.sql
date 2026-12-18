-- Migration: Reconcile C8 and O12 Canonical app.grievance_internal_notes Schema
-- Depends on: 20261129000200_c8_grievance_communication.sql
-- Supports BOTH C8 (author_role, note_body) and O12 (note_type, note_body) cleanly.

ALTER TABLE app.grievance_internal_notes
    ALTER COLUMN author_role SET DEFAULT 'officer';

ALTER TABLE app.grievance_internal_notes
    ADD COLUMN IF NOT EXISTS note_type text NOT NULL DEFAULT 'INVESTIGATION'
        CHECK (note_type IN ('INVESTIGATION', 'SUPERVISOR_GUIDANCE', 'ESCALATION', 'HANDOFF'));

CREATE INDEX IF NOT EXISTS idx_internal_notes_grievance_created
    ON app.grievance_internal_notes (grievance_id, created_at DESC);

ALTER TABLE app.grievance_internal_notes ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_internal_notes FORCE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE app.grievance_internal_notes FROM PUBLIC;
GRANT SELECT, INSERT ON TABLE app.grievance_internal_notes TO authenticated;

-- Canonical staff-only RLS (citizens never have access) covering officer, supervisor, and admin
DROP POLICY IF EXISTS internal_notes_staff_select ON app.grievance_internal_notes;
DROP POLICY IF EXISTS grievance_internal_notes_staff_select ON app.grievance_internal_notes;
CREATE POLICY grievance_internal_notes_staff_select ON app.grievance_internal_notes
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM app.grievances g
            JOIN app.staff_assignments sa
              ON sa.user_id = app.current_actor_id()
             AND sa.is_active = true
             AND sa.role IN ('officer', 'supervisor', 'admin')
            WHERE g.id = app.grievance_internal_notes.grievance_id
              AND g.department_id IS NOT NULL
              AND sa.department_id = g.department_id
              AND (
                  g.assigned_officer_id = sa.user_id
                  OR sa.role = 'admin'
                  OR (
                      g.is_sensitive = false
                      AND (
                          (sa.role = 'officer' AND sa.jurisdiction_id IS NOT NULL AND g.jurisdiction_id = sa.jurisdiction_id)
                          OR (sa.role = 'supervisor' AND (sa.jurisdiction_id IS NULL OR g.jurisdiction_id = sa.jurisdiction_id))
                      )
                  )
              )
        )
    );

DROP POLICY IF EXISTS internal_notes_staff_insert ON app.grievance_internal_notes;
DROP POLICY IF EXISTS grievance_internal_notes_staff_insert ON app.grievance_internal_notes;
CREATE POLICY grievance_internal_notes_staff_insert ON app.grievance_internal_notes
    FOR INSERT TO authenticated
    WITH CHECK (
        author_user_id = app.current_actor_id()
        AND EXISTS (
            SELECT 1
            FROM app.grievances g
            JOIN app.staff_assignments sa
              ON sa.user_id = app.current_actor_id()
             AND sa.is_active = true
             AND sa.role IN ('officer', 'supervisor', 'admin')
            WHERE g.id = app.grievance_internal_notes.grievance_id
              AND g.department_id IS NOT NULL
              AND sa.department_id = g.department_id
        )
    );
