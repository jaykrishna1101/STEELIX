# O2 — Single Grievance Assignment Foundation API Contract

## Purpose

Enables authorized officers and supervisors to inspect department staff candidates and assign (or self-claim) an open grievance while recording `app.grievance_assignments`, `app.grievance_status_history` (when moving from `SUBMITTED` / `TRIAGE_PENDING` to `ASSIGNED`), and `app.audit_events`.

## Endpoints

### `GET /api/v1/officer/departments/{department_id}/staff`

Returns selectable active staff members for `department_id` (optionally filtered by `jurisdiction_id`).

- Calls proposed `SECURITY DEFINER` function `app.list_department_staff(department_id, jurisdiction_id)` when deployed; otherwise falls back safely to caller's own active assignment row with `directory_mode = "self_only_migration_pending"`.

### `POST /api/v1/officer/grievances/{ref_or_id}/assign`

Assigns a grievance to `assigned_officer_id` with optional `assignment_reason` and `jurisdiction_id`.

- Rejects `CLOSED` grievances (`422`), non-staff callers (`403`), and out-of-scope cases (`404`).

### `GET /api/v1/officer/grievances/{ref_or_id}/assignments`

Returns chronological assignment audit records from `app.grievance_assignments`.
