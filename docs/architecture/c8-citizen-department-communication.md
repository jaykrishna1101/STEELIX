# C8 Architecture — Citizen–Department Communication

**Feature ID:** C8 — Citizen–Department Communication  
**Branch:** `feat/C8-citizen-department-communication`  
**Owner:** Developer A  
**Status:** Citizen portal workflow complete; Officer/Department API + service contract implemented & gated behind `app.staff_assignments`; Officer frontend UI integration awaiting Developer B (O1/O2).

---

## 1. Security & Data Separation Model

LokSuno separates **citizen-visible communication** from **internal departmental notes** at the schema, RLS, service, and API DTO layers:

1. **`app.grievance_messages` (Citizen-Visible Thread)**
   - Columns: `id`, `grievance_id`, `sender_user_id`, `sender_type` (`CITIZEN`, `DEPARTMENT_OFFICER`, `SYSTEM`), `message_kind` (`REPLY`, `INFO_REQUEST`, `CLARIFICATION`, `STATUS_NOTE`), `department_id`, `message_body` (1–2000 trimmed chars), `read_by_citizen_at`, `read_by_department_at`, `created_at`.
   - Protected by trigger `app.enforce_grievance_message_immutability` so historical message content, sender attribution, and timestamps can never be edited or spoofed after insertion.
   - Least-privilege column-level `UPDATE (read_by_citizen_at, read_by_department_at)` grants ensure authenticated sessions can only record read timestamps.
2. **`app.grievance_internal_notes` (Staff-Only Private Notes)**
   - Completely isolated table with zero RLS `SELECT` or `INSERT` policies for ordinary citizen accounts.
   - Citizens querying `/api/v1/grievances/{ref_or_id}/messages` never touch `app.grievance_internal_notes` and receive zero internal note fields.

---

## 2. Authorization Rules (Zero Frontend Trust)

- Every request validates a Supabase Bearer token via `get_current_citizen`, extracting `user_id` (`sub`) and running inside `open_rls_transaction(user_id)`.
- **Citizen endpoints (`/api/v1/grievances/{ref_or_id}/messages`)**:
  - Ownership verified against `g.citizen_user_id = app.current_actor_id()`. Cross-citizen queries return HTTP `404`.
  - Server unconditionally hardcodes `sender_type = 'CITIZEN'` and `message_kind` from validated enum (`REPLY` or `CLARIFICATION`). Any payload field attempting to set `sender_type` or `DEPARTMENT_OFFICER` is rejected (`extra="forbid"`, HTTP `422`).
- **Officer/Department endpoints (`/api/v1/officer/grievances/{grievance_id}/...`)**:
  - Frontend headers, query flags, or body role strings are **never** trusted.
  - Authorization queries `app.staff_assignments` inside PostgreSQL (`is_active = true`, `role IN ('officer', 'supervisor')`, `department_id = g.department_id`):
    - **Officers (`role = 'officer'`)**: allowed for assigned grievances (`g.assigned_officer_id = user_id`) OR non-sensitive grievances (`g.is_sensitive = false`) matching their assigned `sa.jurisdiction_id`.
    - **Supervisors (`role = 'supervisor'`)**: read-only on non-sensitive grievances in their department/jurisdiction scope; cannot impersonate `DEPARTMENT_OFFICER` replies, may append supervisor `internal_notes`.
  - Unauthorized users (including regular citizens) receive HTTP `403`.

---

## 3. API & DTO Contracts

### Citizen Endpoints
- `GET /api/v1/grievances/{ref_or_id}/messages?limit=20&offset=0`
  - Returns `ConversationPageResponse`:
    - `grievance_id`, `tracking_ref`, `total_count`, `unread_for_citizen_count`, `limit`, `offset`, `has_more`, `items: GrievanceMessageItem[]` (chronological order `created_at ASC, id ASC`; `unread_for_citizen_count` and pagination computed consistently).
- `POST /api/v1/grievances/{ref_or_id}/messages`
  - Request: `{ "message_body": string (1..2000), "message_kind": "REPLY" | "CLARIFICATION" }` (`extra="forbid"`).
  - Returns `201 Created` with `GrievanceMessageItem`.
- `POST /api/v1/grievances/{ref_or_id}/messages/{message_id}/read`
  - Marks an incoming (`DEPARTMENT_OFFICER` / `SYSTEM`) message as read (`read_by_citizen_at`). Idempotent.

### Officer / Department Contracts (for Developer B O1/O2 Integration)
- `GET /api/v1/officer/grievances/{grievance_id}/messages?limit=20&offset=0`
  - Returns `ConversationPageResponse` with `unread_for_department_count`.
- `POST /api/v1/officer/grievances/{grievance_id}/messages`
  - Request: `{ "message_body": string (1..2000), "message_kind": "REPLY" | "INFO_REQUEST" | "CLARIFICATION" }`.
  - Requires verified active officer scope in `app.staff_assignments`; records `sender_type = 'DEPARTMENT_OFFICER'` and `department_id = g.department_id`.
- `POST /api/v1/officer/grievances/{grievance_id}/messages/{message_id}/read`
  - Marks incoming `CITIZEN` messages as read by department (`read_by_department_at`).
- `GET /api/v1/officer/grievances/{grievance_id}/internal-notes?limit=20&offset=0`
  - Returns `InternalNotePageResponse` (`items: InternalNoteItem[]`).
- `POST /api/v1/officer/grievances/{grievance_id}/internal-notes`
  - Request: `{ "note_body": string (1..4000) }`. Appends a staff-only note (`403` for citizens).

---

## 4. Developer B Dependency Status (O1 / O2)

On the verified `origin/master` baseline (`1605406`):
- `backend/app/api/v1/officer/` and `backend/app/api/v1/departments/` contain only `.gitkeep` placeholders.
- No officer dashboard UI (`O1`) or officer assignment/workflow API (`O2`) exists yet.
- Accordingly:
  - Citizens can view their grievance conversation thread and send replies/clarifications in `GrievanceDetailScreen` cleanly.
  - Officer reply and internal note APIs + PostgreSQL RLS policies are implemented and tested via service/API contracts, awaiting Developer B's O1/O2 officer portal UI and `app.staff_assignments` provisioning workflow.
