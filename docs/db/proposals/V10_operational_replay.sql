-- Proposal V10: Deterministic Operational Event Replay and Historical State Reconstruction
-- Reconstructs operational grievance redressal state at any point in time.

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

GRANT SELECT, INSERT ON app.operational_timeline_snapshots TO authenticated;
ALTER TABLE app.operational_timeline_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.operational_timeline_snapshots FORCE ROW LEVEL SECURITY;

CREATE POLICY operational_snapshots_staff ON app.operational_timeline_snapshots
    FOR ALL TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = auth.uid()
              AND sa.is_active = true
        )
    );
