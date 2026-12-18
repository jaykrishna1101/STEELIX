# O14 — Supervisor Review Queue & Decision Controls API Contract

## Purpose

Dedicated supervisor approval workspace for reviewing `RESOLUTION_PENDING_REVIEW`, reopened, and overdue grievances within departmental scope, while strictly blocking citizens and plain `officer` callers (`403 Forbidden`) and respecting `is_sensitive` privacy isolation.

## Endpoints

### `GET /api/v1/supervisor/review-queue`

Lists non-sensitive grievances requiring supervisor review or escalation intervention.

- **Query params:** `filter_mode = pending_review | reopened | escalated | all` (default `pending_review`).
- **Role check:** Requires active `supervisor` or `admin` role in `app.staff_assignments` (`403` for `officer` or citizen).

### `POST /api/v1/supervisor/grievances/{ref_or_id}/decision`

Records a formal supervisor review decision:

- `APPROVE_RESOLUTION` -> transitions case to `RESOLVED` (sets `resolved_at`)
- `RETURN_TO_OFFICER` -> transitions case back to `IN_PROGRESS`
- `CLOSE_CASE` -> transitions case to `CLOSED` (sets `closed_at`)
