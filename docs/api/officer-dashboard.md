# O1 — Officer Dashboard Foundation API Contract

## Purpose

Provides the staff workspace identity context, assigned-cases list, and officer grievance detail projection strictly gated to active rows in `app.staff_assignments` (`is_active = true`, `role IN ('officer', 'supervisor', 'admin')`).

## Endpoints

### `GET /api/v1/officer/me`

Returns the active staff member's operational scope and case counters.

- **Auth:** Bearer JWT verified via `get_current_citizen`, then PostgreSQL RLS transaction via `open_rls_transaction`.
- **Responses:**
  - `200 OK`: `OfficerContextResponse` (`user_id`, `display_name`, `email`, `primary_role`, `assignments[]`, `assigned_open_count`, `assigned_overdue_count`).
  - `401 Unauthorized`: missing/invalid bearer token.
  - `403 Forbidden`: authenticated user has no active staff assignment.

### `GET /api/v1/officer/assigned-cases`

Lists grievances currently assigned to the authenticated officer (`g.assigned_officer_id = actor.user_id`).

- **Query Parameters:**
  - `status` (optional canonical status filter, e.g. `ASSIGNED`, `IN_PROGRESS`)
  - `priority` (optional `LOW | MEDIUM | HIGH | CRITICAL`)
  - `q` (optional search string matching tracking ref, title, or locality)
  - `limit` (1–100, default `25`)
  - `offset` (`>= 0`, default `0`)
- **Privacy Guard:** List queries never join `app.grievance_private_details` and never expose citizen contact email.

### `GET /api/v1/officer/grievances/{ref_or_id}`

Returns grievance detail for an authorized officer/supervisor using `tracking_ref` or UUID.

- **Privacy & Sensitive Cases:**
  - `is_sensitive` cases remain hidden unless RLS grants access (assigned officer).
  - `private_details` is populated from `app.grievance_private_details` only when `assigned_officer_id == actor.user_id`.
  - When `identity_hiding` is `true`, identity-bearing fields are redacted unless explicitly permitted.
