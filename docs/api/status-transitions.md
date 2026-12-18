# O3 — Canonical Status Transition Engine API Contract

## Purpose

Enforces the LokSuno 10-state grievance lifecycle (`DRAFT` through `CLOSED`), checks role/policy rules (`auto_resolution_allowed`), checks optional optimistic `expected_version`, writes atomic `app.grievance_status_history` + `app.audit_events` rows, and exposes `CanonicalTransitionAdapter` for `C9` dispute-reopen integration.

## Endpoints

### `GET /api/v1/officer/grievances/{ref_or_id}/allowed-transitions`

Returns current status, version, `auto_resolution_allowed`, and allowed next statuses (`status`, `label`, `requires_reason`, `supervisor_only`).

### `POST /api/v1/officer/grievances/{ref_or_id}/status`

Applies a canonical status transition.

- **Body:** `{ "to_status": "IN_PROGRESS", "reason_code": "SITE_INSPECTION", "safe_note": "...", "expected_version": 1 }`
- **Responses:**
  - `200 OK`: `TransitionResponse`
  - `403 Forbidden`: non-staff caller or officer attempting supervisor-gated `RESOLVED` when `auto_resolution_allowed = false`
  - `404 Not Found`: grievance missing or out of scope
  - `409 Conflict`: `expected_version` mismatch
  - `422 Unprocessable Content`: invalid state transition or missing required `reason_code`

## Compatibility Port (`C9` Dispute Reopen)

`app.features.status_transitions.transition_port.CanonicalTransitionAdapter` implements `request_reopen_from_dispute(conn, *, grievance_id, dispute_id, actor_user_id, dispute_reason)`.
