-- Proposal for DB Migration Steward (O12 Private Internal Officer Notes)
-- Do NOT apply directly from Developer B workflow; review and fold into timestamped migration.

CREATE TABLE IF NOT EXISTS app.grievance_internal_notes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    author_user_id uuid NOT NULL REFERENCES app.user_profiles(id),
    note_type text NOT NULL DEFAULT 'INVESTIGATION' CHECK (
        note_type IN ('INVESTIGATION', 'SUPERVISOR_GUIDANCE', 'ESCALATION', 'HANDOFF')
    ),
    note_body text NOT NULL CHECK (char_length(trim(note_body)) >= 2),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_internal_notes_grievance_created
    ON app.grievance_internal_notes (grievance_id, created_at DESC);

ALTER TABLE app.grievance_internal_notes ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON app.grievance_internal_notes FROM PUBLIC;
GRANT SELECT, INSERT ON app.grievance_internal_notes TO authenticated;

-- Strict staff-only RLS: citizens have zero policies and cannot access any row.
CREATE POLICY internal_notes_staff_select ON app.grievance_internal_notes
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
              AND (sa.department_id IS NULL OR sa.department_id = g.department_id)
              AND (
                  g.assigned_officer_id = sa.user_id
                  OR (
                      g.is_sensitive = false
                      AND (sa.jurisdiction_id IS NULL OR sa.jurisdiction_id = g.jurisdiction_id)
                  )
              )
        )
    );

CREATE POLICY internal_notes_staff_insert ON app.grievance_internal_notes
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
              AND (sa.department_id IS NULL OR sa.department_id = g.department_id)
        )
    );
