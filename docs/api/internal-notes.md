# O12 — Private Internal Officer Notes API Contract

## Purpose

Provides an internal-only officer & supervisor collaboration feed per grievance stored strictly separate from citizen-visible status history. Citizens have zero read or query path into `app.grievance_internal_notes`.

## Endpoints

### `GET /api/v1/officer/grievances/{ref_or_id}/internal-notes`

Returns `{ grievance_id, tracking_ref, storage_mode, items }` for active staff within RLS scope.

- Returns `storage_mode: "migration_pending"` cleanly when `O12_internal_notes.sql` has not yet been deployed.

### `POST /api/v1/officer/grievances/{ref_or_id}/internal-notes`

Appends a staff-only note (`note_type`: `INVESTIGATION | SUPERVISOR_GUIDANCE | ESCALATION | HANDOFF`, `note_body`).

- Records an immutable audit event (`grievance.internal_note_added`) without copying sensitive note text into citizen timelines.
