# C9 Architecture — Resolution Feedback & Dispute Workflow

**Feature ID:** C9 — Resolution Satisfaction Feedback & Dispute  
**Branch:** `feat/C9-resolution-feedback-dispute`  
**Owner:** Developer A  
**Status:** Citizen feedback & dispute capture + RLS + typed O3 transition protocol implemented cleanly; live grievance reopening/review state transitions awaiting Developer B's O3 status-transition engine.

---

## 1. Dependency Readiness & O3 Integration Boundary

Inspection of `origin/master` (`1605406`) confirmed:
- `backend/app/api/v1/grievances/.gitkeep` and `backend/app/api/v1/officer/.gitkeep` contain no implementation.
- `supabase/migrations/20261127000800_indexes_grants_and_rls.sql:262` explicitly notes that citizen-driven dispute/reopen transitions are deferred.
- **Developer B's O3 canonical status-transition engine does not exist on `origin/master`.**

Accordingly, C9 obeys strict separation of responsibilities:
1. Citizens **cannot** modify `app.grievances.status` through any C9 endpoint, SQL grant, or frontend action.
2. Submitting a dispute writes an immutable request row into `app.grievance_disputes` with `review_status = 'PENDING'` and **leaves the grievance's `canonical_status` unchanged** until O3 processes it.
3. A typed `CanonicalTransitionPort` Python interface (`Protocol` in `app/services/feedback_dispute_service.py`) defines the exact contract Developer B's O3 engine plugs into when transitioning `RESOLVED | CLOSED -> REOPENED`. Until O3 is integrated, `PendingO3TransitionAdapter` returns `transition_applied = False` and documents the queued status cleanly (`PENDING_O3_ENGINE`).

---

## 2. Database & Security Model

Migration file: `supabase/migrations/20261129000300_c9_resolution_feedback_dispute.sql` (unapplied; awaiting DB owner approval).

1. **`app.grievance_resolution_feedback`**
   - Allowed only when owning citizen's grievance status is `RESOLVED` or `CLOSED` (enforced by API, RLS `WITH CHECK`, and `BEFORE INSERT` trigger `app.validate_c9_feedback_eligibility`).
   - Enforces `rating BETWEEN 1 AND 5`, `resolution_confirmed` boolean, non-empty `feedback_comment` (`1..2000`), and `UNIQUE (grievance_id)` preventing duplicate submissions.
   - Grants `SELECT, INSERT` only to `authenticated` (no `UPDATE` or `DELETE` — immutable history).

2. **`app.grievance_disputes`**
   - Allowed only when owning citizen's grievance status is `RESOLVED` or `CLOSED` (API, RLS, and trigger `app.validate_c9_dispute_submission`).
   - Captures `grievance_id`, `citizen_user_id`, `grievance_status_at_dispute`, `dispute_reason` (`3..500`), optional `supporting_explanation` (`<= 2000`), `review_status` (`PENDING`, `UNDER_REVIEW`, `ACCEPTED_REOPENED`, `REJECTED`), optional `related_status_history_id`, and `created_at`.
   - Partial unique index `uq_grievance_dispute_active` blocks concurrent open (`PENDING`/`UNDER_REVIEW`) disputes for the same grievance without deleting prior audit rows.
   - Citizen insert trigger resets `review_status = 'PENDING'` and nulls all review columns (`reviewed_by_user_id`, `reviewed_at`, `related_status_history_id`). Only staff matching `app.staff_assignments` can update review metadata (`grievance_disputes_staff_review_update`).

---

## 3. API & O3 Transition Contracts

### Citizen Endpoints
- `GET /api/v1/grievances/{ref_or_id}/resolution-feedback`
  - Returns `ResolutionFeedbackOverviewResponse`:
    - `grievance_id`, `tracking_ref`, `canonical_status`
    - `eligible_for_feedback: bool`, `eligible_for_dispute: bool`
    - `feedback: ResolutionFeedbackItem | None`
    - `disputes: list[GrievanceDisputeItem]` (ordered newest first)
    - `has_active_dispute: bool`
    - `o3_integration_status: "PENDING_O3_ENGINE" | "CONNECTED"`
- `POST /api/v1/grievances/{ref_or_id}/resolution-feedback`
  - Body (`extra="forbid"`): `{ "rating": 1..5, "resolution_confirmed": bool, "feedback_comment": string (1..2000) }`.
  - Returns `201 Created`; returns `409 Conflict` on duplicate submission; returns `409 Conflict` if grievance status is not `RESOLVED`/`CLOSED`; returns `404` for cross-citizen access.
- `POST /api/v1/grievances/{ref_or_id}/disputes`
  - Body (`extra="forbid"`): `{ "dispute_reason": string (3..500), "supporting_explanation": string | null }`.
  - Returns `201 Created` (`review_status = "PENDING"`); returns `409 Conflict` if active dispute already exists or grievance status is ineligible; returns `404` for cross-citizen access.

### O3 Canonical Status-Transition Contract (Developer B Integration)
When Developer B implements O3 (`backend/app/api/v1/officer/` / `grievances/`):
1. Implement `CanonicalTransitionPort.request_reopen_from_dispute(conn, grievance_id, dispute_id, actor_user_id, reason_code, note) -> TransitionHookResult`.
2. When an authorized officer/supervisor reviews a pending row in `app.grievance_disputes`:
   - Accepting updates `g.status -> 'REOPENED'`, inserts an immutable row into `app.grievance_status_history` (`from_status = 'RESOLVED'|'CLOSED'`, `to_status = 'REOPENED'`), and sets `app.grievance_disputes.review_status = 'ACCEPTED_REOPENED'` + `related_status_history_id` in the same DB transaction.
   - Rejecting leaves `g.status` unchanged and sets `review_status = 'REJECTED'`, `reviewed_by_user_id`, `reviewed_at`, and `review_decision_note`.
