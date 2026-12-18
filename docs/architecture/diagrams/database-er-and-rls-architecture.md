# HackFusion Physical Database Schema & RLS Security Architecture

- **Schema Status:** Migrations authored in `supabase/migrations/`, **pending owner review and `supabase db push` approval**.
- **Migration Single Source of Truth:** `supabase/config.jsonc` + `supabase/migrations/` (Supabase CLI `3.4.0`; no Alembic).
- **Data API Isolation:** Neither `source_raw` nor `app` is listed in `supabase/config.jsonc` `api.schemas`, keeping PostgREST disabled for internal application/raw tables. FastAPI connects over `DATABASE_URL` (`hackfusion_app`, `NOSUPERUSER`, `NOBYPASSRLS`, `NOINHERIT`) and switches transaction-locally via `SET LOCAL ROLE authenticated` + `set_config('request.jwt.claim.sub', ..., true)`.

## 1. Entity-Relationship Diagram

```mermaid
erDiagram
    AUTH_USERS["auth.users (Supabase-owned)"] ||--|| USER_PROFILES["app.user_profiles"] : "trigger on insert"
    USER_PROFILES ||--o{ STAFF_ASSIGNMENTS["app.staff_assignments"] : "server-provisioned"
    DEPARTMENTS["app.departments"] ||--o{ STAFF_ASSIGNMENTS : "scopes"
    JURISDICTIONS["app.jurisdictions"] ||--o{ STAFF_ASSIGNMENTS : "scopes_optional"
    DEPARTMENTS ||--o{ DEPARTMENT_JURISDICTIONS["app.department_jurisdictions"] : "covers"
    JURISDICTIONS ||--o{ DEPARTMENT_JURISDICTIONS : "mapped_to"

    IMPORT_BATCHES["source_raw.import_batches"] ||--o{ RAW_DEPT["source_raw.raw_department_directory"] : "audits"
    IMPORT_BATCHES ||--o{ RAW_CAT["source_raw.raw_category_master"] : "audits"
    IMPORT_BATCHES ||--o{ RAW_HIST["source_raw.raw_grievance_history"] : "audits"

    DEPARTMENTS ||--o{ CATEGORY_MASTER["app.category_master"] : "responsible_for"
    DEPARTMENTS ||--o{ HISTORICAL_GRIEVANCES["app.historical_grievances"] : "categorizes"
    CATEGORY_MASTER ||--o{ HISTORICAL_GRIEVANCES : "classifies"
    HISTORICAL_GRIEVANCES ||--o{ HISTORICAL_EMBEDDINGS["app.historical_embeddings"] : "versioned_vectors"

    USER_PROFILES ||--o{ GRIEVANCES["app.grievances"] : "submits"
    CATEGORY_MASTER ||--o{ GRIEVANCES : "enforces_policy"
    DEPARTMENTS ||--o{ GRIEVANCES : "routes_to"
    JURISDICTIONS ||--o{ GRIEVANCES : "locates"

    GRIEVANCES ||--|| GRIEVANCE_PRIVATE["app.grievance_private_details"] : "isolates_text_identity"
    GRIEVANCES ||--|| GRIEVANCE_LOCATIONS["app.grievance_locations"] : "isolates_gps_postgis"
    GRIEVANCES ||--o{ GRIEVANCE_ATTACHMENTS["app.grievance_attachments"] : "storage_metadata_only"
    GRIEVANCES ||--o{ GRIEVANCE_STATUS_HISTORY["app.grievance_status_history"] : "tracks_lifecycle"
    GRIEVANCES ||--o{ GRIEVANCE_ASSIGNMENTS["app.grievance_assignments"] : "tracks_routing"

    DEPARTMENTS ||--o{ SLA_CALENDARS["app.department_sla_calendars"] : "configures"
    INCIDENTS["app.incidents"] ||--o{ INCIDENT_LINKS["app.incident_grievance_links"] : "groups"
    GRIEVANCES ||--o{ INCIDENT_LINKS : "linked_without_merging"

    GRIEVANCES ||--o{ WORKFLOW_RUNS["app.workflow_runs"] : "executes"
    WORKFLOW_RUNS ||--o{ EXECUTION_EVENTS["app.execution_events"] : "emits"
    WORKFLOW_JOBS["app.workflow_jobs"] }o--|| GRIEVANCES : "leases"
    OUTBOX_EVENTS["app.outbox_events"] }o--|| GRIEVANCES : "publishes"
    AUDIT_EVENTS["app.audit_events"] }o--o| GRIEVANCES : "audits"
    NOTIFICATIONS["app.notifications"] }o--|| USER_PROFILES : "in_app_inbox"
    NOTIFICATIONS }o--o| GRIEVANCES : "references_safely"
```

## 2. Schema & Table-Group Summary

| Schema / Group | Tables | Purpose & Privacy / Integrity Boundary |
|---|---|---|
| `source_raw` | `import_batches`, `raw_department_directory`, `raw_category_master`, `raw_grievance_history` | Immutable CSV audit staging with SHA-256 checksums, expected vs actual counts, validation errors, and row-numbered raw values. Zero access for `anon`, `authenticated`, or `hackfusion_app`. |
| `app` Reference & History | `departments`, `jurisdictions`, `department_jurisdictions`, `category_master`, `historical_grievances`, `historical_embeddings` | Normalized masters (`20` departments, `16` talukas, `30` category policies, `800` `SYNTHETIC_DEMO` historical cases). Zero fake GPS coordinates on historical cases; HNSW ANN index deferred until embedding model & dimensions are selected. |
| `app` Auth & Staff | `user_profiles`, `staff_assignments` | `user_profiles.id` links to `auth.users(id)` via minimal `SECURITY DEFINER SET search_path = ''` trigger (`app.handle_new_auth_user()`). Staff assignments require `department_id NOT NULL`, officers require `jurisdiction_id NOT NULL`, and provisioning happens strictly via `app.provision_staff_assignment(...)` (revoked from client/runtime roles). |
| `app` Live Grievances & Privacy | `grievances`, `grievance_private_details`, `grievance_locations`, `grievance_attachments`, `grievance_status_history`, `grievance_assignments` | Operational metadata stays on `grievances` (`RESOLVED` and `CLOSED` strictly separate; `trg_enforce_grievance_category_policy` blocks weakening `is_sensitive` / `identity_hiding` / `auto_resolution_allowed`). Raw text/identity stay in `grievance_private_details`; PostGIS `geography(Point,4326)` stays in `grievance_locations`; storage keys/scan state stay in `grievance_attachments` (never binary `bytea`). |
| `app` Incidents & SLA | `incidents`, `incident_grievance_links`, `department_sla_calendars`, `holiday_calendars` | Links related cases via `incident_grievance_links` without merging individual grievance IDs or SLA clocks; supports Maharashtra Mon–Fri defaults vs exempt 24×7 department calendars (`Asia/Kolkata`). |
| `app` AI, Workflows, Audit & In-App Inbox | `ai_assessments`, `policy_decisions`, `workflow_runs`, `execution_events`, `workflow_jobs`, `outbox_events`, `audit_events`, `notifications` | Durable Postgres job queue + transactional `outbox_events` + `execution_events` (`seq_id` for SSE replay) + allow-listed `audit_events` + strictly **in-app only** `notifications` (no external delivery tables or PII). |

## 3. RLS Security Boundaries (`20261127000800_indexes_grants_and_rls.sql`)

- **Anonymous (`anon`):** Zero `USAGE` on `source_raw`/`app` and zero table `GRANT`s; default-deny fails with `InsufficientPrivilege`.
- **Citizens (`authenticated`):** Read/create/limited-update only own `grievances` (`citizen_user_id = app.current_actor_id()`), own `grievance_private_details`, own `grievance_locations`, own `user_profiles`, and own `notifications` (with column-level `UPDATE (read_at)` only). Cannot touch `staff_assignments` writes or other citizens' cases/notifications.
- **Officers (`authenticated` + `staff_assignments`):** Read/update `grievances` strictly where `department_id IS NOT NULL` matches their active officer assignment and either `assigned_officer_id = sa.user_id` OR (`is_sensitive = false` AND `jurisdiction_id = sa.jurisdiction_id`). Restricted `grievance_private_details` and `grievance_locations` are visible ONLY to the citizen owner or explicitly `assigned_officer_id`.
- **Supervisors (`authenticated` + `staff_assignments`):** Read non-sensitive department grievances within their assigned department and optional jurisdiction (`sa.jurisdiction_id IS NULL OR g.jurisdiction_id = sa.jurisdiction_id`). Broad queries cannot expose `is_sensitive = true` or `grievance_private_details`.
- **`NULL`-scope fail-closed:** Any grievance with `department_id IS NULL` or staff record with `department_id IS NULL` never matches any staff RLS predicate.
