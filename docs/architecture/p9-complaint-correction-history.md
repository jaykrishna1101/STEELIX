# P9 — Complaint Correction History Architecture

## 1. Original Submission Preservation Design

P9 guarantees that a citizen's original submission is **never silently overwritten or destroyed**:
1. **`app.grievance_original_snapshots`:** Captures `original_title`, `original_public_summary`, `original_category_id`, `original_jurisdiction_id`, `original_broad_taluka`, `original_broad_locality`, `original_complaint_text`, and `original_submitted_at` once per grievance (insert-only; zero `UPDATE` or `DELETE` grants).
2. **`app.grievance_correction_requests`:** Tracks every proposed correction (`PENDING`, `APPROVED`, `REJECTED`, `CANCELLED`) with `previous_values`, `requested_changes`, `correction_reason`, `grievance_version_at_request`, `reviewed_by_user_id`, `decision_reason`, `applied_at`, and `p1_audit_event_id`.
3. **Pending and Rejected requests** never alter `app.grievances`.

---

## 2. Allowlisted Correction Fields

Only citizen-editable descriptive/triage fields are eligible:
- `title` (5–200 chars)
- `public_summary` (15–5000 chars)
- `category_id` (validated against `app.category_master`)
- `jurisdiction_id` (validated against `app.jurisdictions`)
- `broad_taluka` (2–120 chars)
- `broad_locality` (2–200 chars)

Primary IDs, `citizen_user_id`, `assigned_officer_id`, `status`, `priority`, `sla_due_at`, `exact_point`, credentials, and audit records are strictly forbidden.

---

## 3. P1 Immutable Audit Integration

P9 reuses P2's `P1AuditEventProvider` contract and defines `P1AuditEventWriter` (`Protocol`):
- Default runtime implementation: `UnavailableP1AuditWriter` (`is_available = False`).
- **While P1 is unavailable:**
  - Citizens can submit `PENDING` requests, view original vs current values, view history, and cancel `PENDING` requests.
  - Officers can inspect and `REJECT` requests.
  - Officers attempting to `APPROVE` & apply a correction receive `503 Service Unavailable` (`app.grievances` is **not** modified and no fake audit event ID is fabricated).
- **When P1 is available:**
  - Enforces `actor.user_id != requested_by_user_id` (no self-approval).
  - Enforces optimistic concurrency (`g.version == grievance_version_at_request`, else `409 Conflict`).
  - Writes the immutable P1 audit event inside the same transaction; any audit write failure rolls back the grievance update.

---

## 4. Rollback SQL (If Migration Must Be Reverted)

```sql
DROP POLICY IF EXISTS correction_requests_staff_review ON app.grievance_correction_requests;
DROP POLICY IF EXISTS correction_requests_citizen_cancel ON app.grievance_correction_requests;
DROP POLICY IF EXISTS correction_requests_citizen_insert ON app.grievance_correction_requests;
DROP POLICY IF EXISTS correction_requests_scoped_select ON app.grievance_correction_requests;
DROP POLICY IF EXISTS original_snapshots_owner_insert ON app.grievance_original_snapshots;
DROP POLICY IF EXISTS original_snapshots_scoped_select ON app.grievance_original_snapshots;
DROP TABLE IF EXISTS app.grievance_correction_requests;
DROP TABLE IF EXISTS app.grievance_original_snapshots;
```
