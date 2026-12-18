# V10 — Operational Event Replay API Contract

## Purpose
Provides deterministic operational event timeline traversal and historical grievance state reconstruction (`as_of` query) across status transitions, assignments, and audit events.

## Endpoints

### `GET /api/v1/replay/timeline/{grievance_id}`
Returns the complete chronological operational timeline for a grievance with cursor pagination.

- **Auth:** Bearer JWT required.
- **Query Params:** `limit` (default 50), `cursor` (optional ISO datetime)
- **Response:** `200 OK` `OperationalReplayResponse`
  - `grievance_id`: UUID
  - `tracking_ref`: string
  - `events`: list of `OperationalEventItem`
  - `total_events`: int

### `GET /api/v1/replay/state/{grievance_id}`
Reconstructs the exact state of the grievance as of a given timestamp.

- **Auth:** Bearer JWT required.
- **Query Params:** `as_of` (ISO datetime string)
- **Response:** `200 OK` `HistoricalStateReconstruction`
  - `grievance_id`: UUID
  - `as_of_timestamp`: datetime
  - `status_at_time`: string
  - `assigned_officer_id`: UUID or null
  - `department_id`: UUID or null
  - `events_replayed`: int
