# O9 — Bulk Assignment API Contract

## Purpose

Enables supervisors and authorized officers to preview and execute multi-grievance officer assignments (up to 50 grievances per batch) with savepoint-isolated partial-failure reporting.

## Endpoints

### `POST /api/v1/officer/grievances/bulk-assign/preview`

Evaluates each requested `grievance_id` under the caller's PostgreSQL RLS scope without mutating state.

- Flags `CLOSED` or out-of-scope grievances with `eligible: false` and explicit reasons.

### `POST /api/v1/officer/grievances/bulk-assign/execute`

Commits eligible assignments inside per-item `SAVEPOINT`s so an individual conflict (`CLOSED`, `InsufficientPrivilege`, not found) is reported cleanly as `"skipped"` or `"failed"` without aborting valid items.
