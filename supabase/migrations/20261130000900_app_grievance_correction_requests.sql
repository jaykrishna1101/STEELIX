-- Migration 0009: P9 Complaint Correction History (Original Snapshots & Correction Requests)
-- NOTE: Do NOT apply directly to hosted Supabase without database owner approval.

-- 1. Immutable original citizen submission snapshot (captured once, never overwritten)
CREATE TABLE IF NOT EXISTS app.grievance_original_snapshots (
    grievance_id uuid PRIMARY KEY REFERENCES app.grievances(id) ON DELETE CASCADE,
    original_title text NOT NULL,
    original_public_summary text NOT NULL,
    original_category_id text NOT NULL REFERENCES app.category_master(category_id),
    original_jurisdiction_id uuid NULL REFERENCES app.jurisdictions(id),
    original_broad_taluka text NULL,
    original_broad_locality text NULL,
    original_complaint_text text NULL,
    original_submitted_at timestamptz NOT NULL,
    captured_at timestamptz NOT NULL DEFAULT now()
);

-- 2. Citizen correction request & review lifecycle table
CREATE TABLE IF NOT EXISTS app.grievance_correction_requests (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    requested_by_user_id uuid NOT NULL REFERENCES app.user_profiles(id),
    requested_changes jsonb NOT NULL,
    previous_values jsonb NOT NULL,
    correction_reason text NOT NULL CHECK (
        char_length(btrim(correction_reason)) BETWEEN 5 AND 1000
    ),
    status text NOT NULL DEFAULT 'PENDING' CHECK (
        status IN ('PENDING', 'APPROVED', 'REJECTED', 'CANCELLED')
    ),
    grievance_version_at_request integer NOT NULL CHECK (grievance_version_at_request >= 1),
    reviewed_by_user_id uuid NULL REFERENCES app.user_profiles(id),
    reviewed_at timestamptz NULL,
    decision_reason text NULL,
    applied_at timestamptz NULL,
    p1_audit_event_id text NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT chk_correction_no_self_approve CHECK (
        status <> 'APPROVED' OR reviewed_by_user_id IS DISTINCT FROM requested_by_user_id
    )
);

CREATE INDEX IF NOT EXISTS idx_correction_requests_grievance
    ON app.grievance_correction_requests (grievance_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_correction_requests_status
    ON app.grievance_correction_requests (status, created_at DESC);

CREATE UNIQUE INDEX IF NOT EXISTS uq_correction_one_pending_per_grievance
    ON app.grievance_correction_requests (grievance_id)
    WHERE status = 'PENDING';

-- 3. Least-privilege grants & RLS
GRANT SELECT, INSERT ON app.grievance_original_snapshots TO authenticated;
GRANT SELECT, INSERT ON app.grievance_correction_requests TO authenticated;
GRANT UPDATE (status, reviewed_by_user_id, reviewed_at, decision_reason, applied_at, p1_audit_event_id, updated_at)
    ON app.grievance_correction_requests TO authenticated;

ALTER TABLE app.grievance_original_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_correction_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_original_snapshots FORCE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_correction_requests FORCE ROW LEVEL SECURITY;

-- Snapshots: readable by citizen owner or authorized staff via app.grievances RLS
CREATE POLICY original_snapshots_scoped_select ON app.grievance_original_snapshots
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_original_snapshots.grievance_id
        )
    );

CREATE POLICY original_snapshots_owner_insert ON app.grievance_original_snapshots
    FOR INSERT TO authenticated
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_original_snapshots.grievance_id
              AND g.citizen_user_id = app.current_actor_id()
        )
    );

-- Correction requests: citizen owner sees/inserts/cancels own; staff see/review within dept scope
CREATE POLICY correction_requests_scoped_select ON app.grievance_correction_requests
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_correction_requests.grievance_id
        )
    );

CREATE POLICY correction_requests_citizen_insert ON app.grievance_correction_requests
    FOR INSERT TO authenticated
    WITH CHECK (
        requested_by_user_id = app.current_actor_id()
        AND status = 'PENDING'
        AND EXISTS (
            SELECT 1 FROM app.grievances g
            WHERE g.id = app.grievance_correction_requests.grievance_id
              AND g.citizen_user_id = app.current_actor_id()
        )
    );

CREATE POLICY correction_requests_citizen_cancel ON app.grievance_correction_requests
    FOR UPDATE TO authenticated
    USING (
        requested_by_user_id = app.current_actor_id()
        AND status = 'PENDING'
    )
    WITH CHECK (
        requested_by_user_id = app.current_actor_id()
        AND status = 'CANCELLED'
    );

CREATE POLICY correction_requests_staff_review ON app.grievance_correction_requests
    FOR UPDATE TO authenticated
    USING (
        status = 'PENDING'
        AND requested_by_user_id IS DISTINCT FROM app.current_actor_id()
        AND EXISTS (
            SELECT 1
            FROM app.grievances g
            JOIN app.staff_assignments sa
              ON sa.department_id = g.department_id
             AND sa.user_id = app.current_actor_id()
             AND sa.is_active = true
             AND sa.role IN ('officer', 'supervisor')
            WHERE g.id = app.grievance_correction_requests.grievance_id
        )
    )
    WITH CHECK (
        status IN ('APPROVED', 'REJECTED')
        AND reviewed_by_user_id = app.current_actor_id()
        AND requested_by_user_id IS DISTINCT FROM app.current_actor_id()
    );
