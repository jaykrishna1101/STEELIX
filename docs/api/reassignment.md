# O11 — Reassignment History & Reason Capture API Contract

## Purpose

Captures mandatory reasons whenever a grievance is transferred between officers, closes prior active assignment windows (`effective_to`), records immutable handoff audit metadata (`previous_officer_id` -> `new_officer_id`), and exposes the chronological reassignment timeline.

## Endpoints

### `POST /api/v1/officer/grievances/{ref_or_id}/reassign`

Reassigns an open grievance to a different `new_officer_id` with a required `reassignment_reason` (`>= 5` chars).

- Rejects `CLOSED` grievances (`422`) and no-op reassignment to the same current assignee (`422`).
- Checks optional `expected_version` (`409` conflict).

### `GET /api/v1/officer/grievances/{ref_or_id}/reassignments`

Returns the chronological reassignment timeline (`effective_from`, `effective_to`, `previous_officer_id`, `assigned_officer_id`, `assignment_reason`, `is_current`).
