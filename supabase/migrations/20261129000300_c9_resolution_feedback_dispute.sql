-- Migration C9: Citizen Resolution Satisfaction Feedback & Dispute Workflow
-- NOTE: Unapplied migration artifact for database owner review & approval.
-- Builds on 0004 (app.user_profiles, app.staff_assignments), 0005 (app.grievances,
-- app.grievance_status_history), and 0008 (app.current_actor_id(), strict grants & RLS).
-- Note: Citizens remain blocked from directly updating app.grievances.status; disputes
-- enter a review queue processed exclusively via Developer B's canonical O3 transition engine.

-- =============================================================================
-- 1. Citizen Resolution Satisfaction Feedback (Immutable, One per Grievance)
-- =============================================================================
CREATE TABLE IF NOT EXISTS app.grievance_resolution_feedback (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    citizen_user_id uuid NOT NULL REFERENCES app.user_profiles(id),
    grievance_status_at_submission text NOT NULL CHECK (
        grievance_status_at_submission IN ('RESOLVED', 'CLOSED')
    ),
    rating integer NOT NULL CHECK (rating BETWEEN 1 AND 5),
    resolution_confirmed boolean NOT NULL,
    feedback_comment text NOT NULL CHECK (
        char_length(btrim(feedback_comment)) BETWEEN 1 AND 2000
    ),
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_grievance_feedback_per_grievance UNIQUE (grievance_id)
);

-- =============================================================================
-- 2. Citizen Resolution Disputes (Pending Review Requests for O3 Transition)
-- =============================================================================
CREATE TABLE IF NOT EXISTS app.grievance_disputes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    citizen_user_id uuid NOT NULL REFERENCES app.user_profiles(id),
    grievance_status_at_dispute text NOT NULL CHECK (
        grievance_status_at_dispute IN ('RESOLVED', 'CLOSED')
    ),
    dispute_reason text NOT NULL CHECK (
        char_length(btrim(dispute_reason)) BETWEEN 3 AND 500
    ),
    supporting_explanation text NULL CHECK (
        supporting_explanation IS NULL OR char_length(btrim(supporting_explanation)) <= 2000
    ),
    review_status text NOT NULL DEFAULT 'PENDING' CHECK (
        review_status IN ('PENDING', 'UNDER_REVIEW', 'ACCEPTED_REOPENED', 'REJECTED')
    ),
    related_status_history_id uuid NULL REFERENCES app.grievance_status_history(id),
    reviewed_by_user_id uuid NULL REFERENCES app.user_profiles(id),
    review_decision_note text NULL CHECK (
        review_decision_note IS NULL OR char_length(btrim(review_decision_note)) <= 1000
    ),
    reviewed_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT chk_dispute_review_metadata CHECK (
        review_status IN ('PENDING', 'UNDER_REVIEW')
        OR reviewed_at IS NOT NULL
    )
);

-- Allow at most one open dispute request per grievance while preserving prior audit rows.
CREATE UNIQUE INDEX IF NOT EXISTS uq_grievance_dispute_active
    ON app.grievance_disputes (grievance_id)
    WHERE review_status IN ('PENDING', 'UNDER_REVIEW');

CREATE INDEX IF NOT EXISTS idx_grievance_disputes_grievance_created
    ON app.grievance_disputes (grievance_id, created_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_grievance_feedback_citizen_created
    ON app.grievance_resolution_feedback (citizen_user_id, created_at DESC);

-- =============================================================================
-- 3. Database Integrity Triggers (Eligibility & Immutability Enforcement)
-- =============================================================================
CREATE OR REPLACE FUNCTION app.validate_c9_feedback_eligibility()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_status text;
BEGIN
    SELECT g.status INTO v_status
    FROM app.grievances g
    WHERE g.id = new.grievance_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Target grievance does not exist.';
    END IF;

    IF v_status NOT IN ('RESOLVED', 'CLOSED') THEN
        RAISE EXCEPTION 'Resolution feedback is only allowed when grievance status is RESOLVED or CLOSED (current: %).', v_status;
    END IF;

    new.grievance_status_at_submission := v_status;
    RETURN new;
END;
$$;

DROP TRIGGER IF EXISTS trg_validate_c9_feedback_eligibility ON app.grievance_resolution_feedback;
CREATE TRIGGER trg_validate_c9_feedback_eligibility
    BEFORE INSERT ON app.grievance_resolution_feedback
    FOR EACH ROW
    EXECUTE FUNCTION app.validate_c9_feedback_eligibility();

CREATE OR REPLACE FUNCTION app.validate_c9_dispute_submission()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_status text;
BEGIN
    SELECT g.status INTO v_status
    FROM app.grievances g
    WHERE g.id = new.grievance_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Target grievance does not exist.';
    END IF;

    IF v_status NOT IN ('RESOLVED', 'CLOSED') THEN
        RAISE EXCEPTION 'Resolution disputes are only allowed when grievance status is RESOLVED or CLOSED (current: %).', v_status;
    END IF;

    -- Citizens may only submit a pending dispute; review fields are server/O3-controlled.
    new.grievance_status_at_dispute := v_status;
    new.review_status := 'PENDING';
    new.related_status_history_id := NULL;
    new.reviewed_by_user_id := NULL;
    new.review_decision_note := NULL;
    new.reviewed_at := NULL;
    RETURN new;
END;
$$;

DROP TRIGGER IF EXISTS trg_validate_c9_dispute_submission ON app.grievance_disputes;
CREATE TRIGGER trg_validate_c9_dispute_submission
    BEFORE INSERT ON app.grievance_disputes
    FOR EACH ROW
    EXECUTE FUNCTION app.validate_c9_dispute_submission();

CREATE OR REPLACE FUNCTION app.enforce_c9_dispute_immutable_fields()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    IF new.id IS DISTINCT FROM old.id
       OR new.grievance_id IS DISTINCT FROM old.grievance_id
       OR new.citizen_user_id IS DISTINCT FROM old.citizen_user_id
       OR new.grievance_status_at_dispute IS DISTINCT FROM old.grievance_status_at_dispute
       OR new.dispute_reason IS DISTINCT FROM old.dispute_reason
       OR new.supporting_explanation IS DISTINCT FROM old.supporting_explanation
       OR new.created_at IS DISTINCT FROM old.created_at
    THEN
        RAISE EXCEPTION 'Original dispute submission details are immutable.';
    END IF;

    RETURN new;
END;
$$;

DROP TRIGGER IF EXISTS trg_c9_dispute_immutable ON app.grievance_disputes;
CREATE TRIGGER trg_c9_dispute_immutable
    BEFORE UPDATE ON app.grievance_disputes
    FOR EACH ROW
    EXECUTE FUNCTION app.enforce_c9_dispute_immutable_fields();

-- =============================================================================
-- 4. Least-Privilege Grants (Default-Deny)
-- =============================================================================
REVOKE ALL ON TABLE app.grievance_resolution_feedback FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE app.grievance_disputes FROM PUBLIC, anon, authenticated;

-- Feedback is append-only: no UPDATE or DELETE granted to authenticated.
GRANT SELECT, INSERT ON TABLE app.grievance_resolution_feedback TO authenticated;

-- Disputes are append-only by citizens; only review columns may be updated by staff/O3.
GRANT SELECT, INSERT ON TABLE app.grievance_disputes TO authenticated;
GRANT UPDATE (
    review_status,
    related_status_history_id,
    reviewed_by_user_id,
    review_decision_note,
    reviewed_at
) ON TABLE app.grievance_disputes TO authenticated;

-- =============================================================================
-- 5. Row-Level Security Policies
-- =============================================================================
ALTER TABLE app.grievance_resolution_feedback ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.grievance_disputes ENABLE ROW LEVEL SECURITY;

-- Citizen owner or scoped department staff can read feedback.
CREATE POLICY grievance_feedback_select ON app.grievance_resolution_feedback
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM app.grievances g
            WHERE g.id = app.grievance_resolution_feedback.grievance_id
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

-- Only owning citizen can submit feedback on eligible resolved grievances.
CREATE POLICY grievance_feedback_citizen_insert ON app.grievance_resolution_feedback
    FOR INSERT TO authenticated
    WITH CHECK (
        citizen_user_id = app.current_actor_id()
        AND EXISTS (
            SELECT 1
            FROM app.grievances g
            WHERE g.id = app.grievance_resolution_feedback.grievance_id
              AND g.citizen_user_id = app.current_actor_id()
              AND g.status IN ('RESOLVED', 'CLOSED')
        )
    );

-- Citizen owner or scoped department staff can read disputes.
CREATE POLICY grievance_disputes_select ON app.grievance_disputes
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM app.grievances g
            WHERE g.id = app.grievance_disputes.grievance_id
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

-- Only owning citizen can create a PENDING dispute for an eligible resolved grievance.
CREATE POLICY grievance_disputes_citizen_insert ON app.grievance_disputes
    FOR INSERT TO authenticated
    WITH CHECK (
        citizen_user_id = app.current_actor_id()
        AND review_status = 'PENDING'
        AND related_status_history_id IS NULL
        AND reviewed_by_user_id IS NULL
        AND reviewed_at IS NULL
        AND EXISTS (
            SELECT 1
            FROM app.grievances g
            WHERE g.id = app.grievance_disputes.grievance_id
              AND g.citizen_user_id = app.current_actor_id()
              AND g.status IN ('RESOLVED', 'CLOSED')
        )
    );

-- Only authorized department staff (O3 workflow) can update dispute review state; citizens cannot.
CREATE POLICY grievance_disputes_staff_review_update ON app.grievance_disputes
    FOR UPDATE TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM app.grievances g
            JOIN app.staff_assignments sa
              ON sa.user_id = app.current_actor_id()
            WHERE g.id = app.grievance_disputes.grievance_id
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
    WITH CHECK (
        reviewed_by_user_id = app.current_actor_id()
        AND EXISTS (
            SELECT 1
            FROM app.grievances g
            JOIN app.staff_assignments sa
              ON sa.user_id = app.current_actor_id()
            WHERE g.id = app.grievance_disputes.grievance_id
              AND sa.is_active = true
              AND g.department_id IS NOT NULL
              AND sa.department_id = g.department_id
        )
    );

-- =============================================================================
-- Manual Rollback Reference (do not execute automatically in forward runs)
-- =============================================================================
-- DROP POLICY IF EXISTS grievance_disputes_staff_review_update ON app.grievance_disputes;
-- DROP POLICY IF EXISTS grievance_disputes_citizen_insert ON app.grievance_disputes;
-- DROP POLICY IF EXISTS grievance_disputes_select ON app.grievance_disputes;
-- DROP POLICY IF EXISTS grievance_feedback_citizen_insert ON app.grievance_resolution_feedback;
-- DROP POLICY IF EXISTS grievance_feedback_select ON app.grievance_resolution_feedback;
-- DROP TRIGGER IF EXISTS trg_c9_dispute_immutable ON app.grievance_disputes;
-- DROP FUNCTION IF EXISTS app.enforce_c9_dispute_immutable_fields();
-- DROP TRIGGER IF EXISTS trg_validate_c9_dispute_submission ON app.grievance_disputes;
-- DROP FUNCTION IF EXISTS app.validate_c9_dispute_submission();
-- DROP TRIGGER IF EXISTS trg_validate_c9_feedback_eligibility ON app.grievance_resolution_feedback;
-- DROP FUNCTION IF EXISTS app.validate_c9_feedback_eligibility();
-- DROP TABLE IF EXISTS app.grievance_disputes;
-- DROP TABLE IF EXISTS app.grievance_resolution_feedback;
