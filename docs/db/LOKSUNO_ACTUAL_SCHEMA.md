# LokSuno — Actual Database Schema & Entity Relationship Map

**Audit Date:** 2026-11-30  
**Git Branch / HEAD:** `integration-loksuno-consolidation` @ `911d13c27d872322a2998be73ab89041e282b86a`  
**Supabase Project Ref:** `derkqrxjvjwyhkpbugsf` (`PostgreSQL 17.12`, `ap-south-1`)  

This document records the **actual verified live database** separately from unapplied migration files, SQL proposals, and unbacked code references.

---

## 1. Classification Legend

- **VERIFIED (Live DB):** Confirmed present in hosted Supabase (`derkqrxjvjwyhkpbugsf`) via read-only catalog inspection on 2026-11-30.
- **MIGRATION-ONLY (Unapplied):** Present in `supabase/migrations/` or `supabase/policies/`, **not** in `supabase_migrations.schema_migrations`, and **not** present in the live database.
- **PROPOSED:** Present in `docs/db/proposals/*.sql` only; not folded into timestamped migrations and **not** present in the live database.
- **MISSING DDL (Code-Referenced):** Queried by backend Python code (`backend/app/`) with **no** migration or SQL proposal.

---

## 2. Mermaid Entity Relationship Diagram (Verified Live Schema)

> Only **VERIFIED** live tables in `app`, `source_raw`, and `auth.users` are included in this ER diagram.

```mermaid
erDiagram
    AUTH_USERS ||--|| USER_PROFILES : "id (1:1)"
    AUTH_USERS ||--o{ STAFF_ASSIGNMENTS : "created_by"
    USER_PROFILES ||--o{ STAFF_ASSIGNMENTS : "user_id"
    DEPARTMENTS ||--o{ STAFF_ASSIGNMENTS : "department_id"
    JURISDICTIONS ||--o{ STAFF_ASSIGNMENTS : "jurisdiction_id"

    IMPORT_BATCHES ||--o{ RAW_DEPARTMENT_DIRECTORY : "batch_id"
    IMPORT_BATCHES ||--o{ RAW_CATEGORY_MASTER : "batch_id"
    IMPORT_BATCHES ||--o{ RAW_GRIEVANCE_HISTORY : "batch_id"
    IMPORT_BATCHES ||--o{ DEPARTMENTS : "source_batch_id"
    IMPORT_BATCHES ||--o{ DEPARTMENT_JURISDICTIONS : "source_batch_id"
    IMPORT_BATCHES ||--o{ CATEGORY_MASTER : "source_batch_id"
    IMPORT_BATCHES ||--o{ HISTORICAL_GRIEVANCES : "source_batch_id"

    DEPARTMENTS ||--o{ DEPARTMENT_JURISDICTIONS : "department_id"
    JURISDICTIONS ||--o{ DEPARTMENT_JURISDICTIONS : "jurisdiction_id"
    JURISDICTIONS ||--o{ JURISDICTIONS : "parent_jurisdiction_id"
    DEPARTMENTS ||--o{ CATEGORY_MASTER : "responsible_department_id"
    DEPARTMENTS ||--o{ DEPARTMENT_SLA_CALENDARS : "department_id"

    CATEGORY_MASTER ||--o{ HISTORICAL_GRIEVANCES : "category_id"
    DEPARTMENTS ||--o{ HISTORICAL_GRIEVANCES : "department_id"
    JURISDICTIONS ||--o{ HISTORICAL_GRIEVANCES : "jurisdiction_id"
    HISTORICAL_GRIEVANCES ||--o{ HISTORICAL_EMBEDDINGS : "historical_grievance_id"

    USER_PROFILES ||--o{ GRIEVANCES : "citizen_user_id"
    USER_PROFILES ||--o{ GRIEVANCES : "assigned_officer_id"
    CATEGORY_MASTER ||--o{ GRIEVANCES : "category_id"
    DEPARTMENTS ||--o{ GRIEVANCES : "department_id"
    JURISDICTIONS ||--o{ GRIEVANCES : "jurisdiction_id"

    GRIEVANCES ||--|| GRIEVANCE_PRIVATE_DETAILS : "grievance_id (1:1)"
    GRIEVANCES ||--|| GRIEVANCE_LOCATIONS : "grievance_id (1:1)"
    GRIEVANCES ||--o{ GRIEVANCE_ATTACHMENTS : "grievance_id"
    USER_PROFILES ||--o{ GRIEVANCE_ATTACHMENTS : "uploaded_by"
    GRIEVANCES ||--o{ GRIEVANCE_STATUS_HISTORY : "grievance_id"
    USER_PROFILES ||--o{ GRIEVANCE_STATUS_HISTORY : "changed_by_user_id"
    GRIEVANCES ||--o{ GRIEVANCE_ASSIGNMENTS : "grievance_id"
    DEPARTMENTS ||--o{ GRIEVANCE_ASSIGNMENTS : "department_id"
    JURISDICTIONS ||--o{ GRIEVANCE_ASSIGNMENTS : "jurisdiction_id"
    USER_PROFILES ||--o{ GRIEVANCE_ASSIGNMENTS : "assigned_officer_id"

    DEPARTMENTS ||--o{ INCIDENTS : "department_id"
    JURISDICTIONS ||--o{ INCIDENTS : "jurisdiction_id"
    USER_PROFILES ||--o{ INCIDENTS : "created_by_user_id"
    INCIDENTS ||--o{ INCIDENT_GRIEVANCE_LINKS : "incident_id"
    GRIEVANCES ||--o{ INCIDENT_GRIEVANCE_LINKS : "grievance_id"

    GRIEVANCES ||--o{ WORKFLOW_RUNS : "grievance_id"
    WORKFLOW_RUNS ||--o{ WORKFLOW_JOBS : "workflow_run_id"
    GRIEVANCES ||--o{ WORKFLOW_JOBS : "grievance_id"
    WORKFLOW_RUNS ||--o{ AI_ASSESSMENTS : "workflow_run_id"
    GRIEVANCES ||--o{ AI_ASSESSMENTS : "grievance_id"
    CATEGORY_MASTER ||--o{ AI_ASSESSMENTS : "suggested_category_id"
    GRIEVANCES ||--o{ POLICY_DECISIONS : "grievance_id"
    CATEGORY_MASTER ||--o{ POLICY_DECISIONS : "category_id"
    WORKFLOW_RUNS ||--o{ EXECUTION_EVENTS : "workflow_run_id"
    GRIEVANCES ||--o{ EXECUTION_EVENTS : "grievance_id"
    GRIEVANCES ||--o{ AUDIT_EVENTS : "grievance_id"
    USER_PROFILES ||--o{ AUDIT_EVENTS : "actor_user_id"
    GRIEVANCES ||--o{ NOTIFICATIONS : "grievance_id"
    USER_PROFILES ||--o{ NOTIFICATIONS : "recipient_user_id"
```

---

## 3. Verified Live Database Inventory (`derkqrxjvjwyhkpbugsf`)

- **Applied Migrations (`supabase_migrations.schema_migrations`):** 8 baseline migrations (`20261127000100` through `20261127000800`).
- **Enabled Extensions:** `pg_stat_statements` (1.11), `pgcrypto` (1.3), `plpgsql` (1.0), `postgis` (3.3.7), `supabase_vault` (0.3.2), `uuid-ossp` (1.1), `vector` (0.8.2).
- **RLS Enforcement:** `enabled=true, force=true` on all 30 live tables in `app` and `source_raw`.
- **Storage Bucket:** `Greviance_uploads` (`public=false`, `file_size_limit=10485760`, `allowed_mime_types=NULL`, 0 objects, **0 storage RLS policies**).

### 3.1 `source_raw` Schema (4 Tables — Ingestion & Provenance)

| Table | Live Rows | Primary Key | Purpose & Key Columns |
|---|---:|---|---|
| `source_raw.import_batches` | 36 | `id` (`uuid`) | Batch audit log (`dataset_name`, `source_file_name`, `file_sha256`, `expected_record_count`, `actual_imported_count`, `import_status`, `validation_errors`) |
| `source_raw.raw_department_directory` | 20 | `(batch_id, source_row_number)` | Raw CSV staging for 20 departments (`department_id`, `department_name`, `service_scope`, `jurisdiction_type`, `jurisdiction_mapping`, `contact_email_demo`, `contact_channel`, `mock_webhook_id`, `is_real_contact`, `notes`) |
| `source_raw.raw_category_master` | 30 | `(batch_id, source_row_number)` | Raw CSV staging for 30 categories (`category_id`, `category`, `subcategory`, `responsible_department_id`, `sla_days`, `sensitive`, `identity_hiding`, `default_priority`, `auto_resolution_allowed`, `policy_note`) |
| `source_raw.raw_grievance_history` | 800 | `(batch_id, source_row_number)` | Raw CSV staging for 800 historical grievances (`grievance_id`, `complaint_text`, `category_id`, `department_id`, `broad_location_taluka`, `broad_location_locality`, `submission_date`, `resolution_date`, `status`, `resolution_text`, `citizen_feedback`, `priority`, `sla_days`, `sensitive`, `identity_hiding`, `resolution_actor`, `ai_auto_closed`, `data_origin`) |

### 3.2 `app` Reference & Historical Data (6 Tables)

| Table | Live Rows | PK / Unique | Key Columns & Constraints |
|---|---:|---|---|
| `app.departments` | 20 | PK `id`; UQ `source_department_id` | `department_name`, `service_scope`, `jurisdiction_type`, `contact_email_demo`, `contact_channel_demo`, `mock_webhook_id`, `is_real_contact` (`false`), `is_exempt_24x7`, `source_batch_id` -> `import_batches.id` |
| `app.jurisdictions` | 16 | PK `id`; UQ `jurisdiction_code` | `name`, `jurisdiction_level` (`DISTRICT`/`TALUKA`/`WARD`/`ZONE`), `parent_jurisdiction_id` -> `jurisdictions.id` (`chk_jurisdiction_no_self_parent`), `boundary` (`geography`, **0 of 16 populated**) |
| `app.department_jurisdictions` | 320 | PK `(department_id, jurisdiction_id)` | Synthetic uniform cross-link (all 20 departments × 16 talukas); FKs to `departments` & `jurisdictions` (`ON DELETE CASCADE`) |
| `app.category_master` | 30 | PK `category_id` (`text`) | `category_name`, `subcategory`, `responsible_department_id` -> `departments.id`, `source_department_id` -> `departments.source_department_id`, `default_assignee_label`, `sla_days > 0`, `sensitive`, `identity_hiding`, `default_priority`, `auto_resolution_allowed`, `chk_category_sensitive_no_auto_resolve` |
| `app.historical_grievances` | 800 | PK `grievance_id` (`text`) | `category_id`, `department_id`, `source_department_id`, `jurisdiction_id`, `complaint_text`, `broad_location_taluka`, `broad_location_locality`, `submission_date`, `resolution_date`, `status` (`Submitted`/`In Progress`/`Resolved`/`Closed`), `resolution_text`, `citizen_feedback`, `priority`, `sla_days > 0`, `sensitive`, `identity_hiding`, `resolution_actor`, `ai_auto_closed`, `data_origin = 'SYNTHETIC_DEMO'`, `chk_historical_sensitive_not_ai_closed` |
| `app.historical_embeddings` | 0 | PK `id`; UQ `(historical_grievance_id, model_name, model_version)` | `historical_grievance_id` -> `historical_grievances.grievance_id` (`CASCADE`), `model_name`, `model_version`, `dimensions > 0`, `embedding` (`vector`), `content_sha256` |

### 3.3 `app` Users & Staff (2 Tables)

| Table | Live Rows | PK / Unique | Key Columns & Constraints |
|---|---:|---|---|
| `app.user_profiles` | 2 | PK `id` -> `auth.users(id)` (`CASCADE`) | `display_name`, `preferred_language` (`en`/`hi`/`mr`), `created_at`, `updated_at` |
| `app.staff_assignments` | 0 | PK `id`; partial UQs `uq_staff_active_dept_wide`, `uq_staff_active_with_jurisdiction` | `user_id` -> `user_profiles.id` (`CASCADE`), `department_id` -> `departments.id` (`RESTRICT`), `jurisdiction_id` -> `jurisdictions.id` (`RESTRICT`), `role` (`officer`/`supervisor`/`admin`), `is_active`, `created_by` -> `auth.users(id)`, `chk_officer_requires_jurisdiction` |

### 3.4 `app` Grievances, Privacy, Locations, Evidence & Lifecycle (6 Tables)

| Table | Live Rows | PK / Unique | Key Columns & Constraints |
|---|---:|---|---|
| `app.grievances` | 1 | PK `id`; UQ `tracking_ref` | `citizen_user_id` -> `user_profiles.id`, `category_id` -> `category_master.category_id`, `department_id` -> `departments.id`, `jurisdiction_id` -> `jurisdictions.id`, `assigned_officer_id` -> `user_profiles.id`, `status` (`DRAFT`/`SUBMITTED`/`TRIAGE_PENDING`/`NEEDS_CLARIFICATION`/`ASSIGNED`/`IN_PROGRESS`/`RESOLUTION_PENDING_REVIEW`/`RESOLVED`/`REOPENED`/`CLOSED`), `priority` (`CRITICAL`/`HIGH`/`MEDIUM`/`LOW`), `is_sensitive`, `identity_hiding`, `auto_resolution_allowed`, `title`, `public_summary`, `broad_taluka`, `broad_locality`, `preferred_language`, `sla_due_at`, `critical_ack_due_at`, `sla_calendar_version`, `version >= 1`, `resolved_at`, `closed_at`; `chk_grievance_sensitive_no_auto_resolve`, `chk_grievance_closed_after_resolved`; trigger `trg_enforce_grievance_category_policy` |
| `app.grievance_private_details` | 1 | PK `grievance_id` -> `grievances.id` (`CASCADE`) | `raw_complaint_text`, `confirmed_structured_draft` (`jsonb`), `reporter_display_name`, `reporter_contact_hint` |
| `app.grievance_locations` | 1 | PK `grievance_id` -> `grievances.id` (`CASCADE`) | `exact_point` (`geography`), `location_source` (`BROWSER_GPS_CONFIRMED`/`LOCALITY_FALLBACK`/`UNKNOWN`), `accuracy_metres`, `consent_granted_at`, `captured_at`, `confirmed_by_citizen_at`, `chk_gps_requires_consent_and_confirmation`; GiST index `idx_grievance_locations_point_gist` |
| `app.grievance_attachments` | 0 | PK `id`; UQ `storage_object_key` | `grievance_id` -> `grievances.id` (`CASCADE`), `uploaded_by` -> `user_profiles.id`, `storage_bucket`, `storage_object_key`, `original_filename`, `declared_mime_type`, `verified_mime_type`, `file_size_bytes > 0`, `sha256` (`^[0-9a-f]{64}$`), `scan_status` (`QUARANTINED`/`CLEAN`/`REJECTED`/`SCAN_UNAVAILABLE`), `visibility` (`OWNER_ONLY`/`CASE_RESTRICTED`), `deleted_at` |
| `app.grievance_status_history` | 1 | PK `id` | `grievance_id` -> `grievances.id` (`CASCADE`), `from_status`, `to_status`, `changed_by_user_id` -> `user_profiles.id`, `actor_kind` (`citizen`/`officer`/`supervisor`/`agent`/`system`), `reason_code`, `safe_note` |
| `app.grievance_assignments` | 0 | PK `id` | `grievance_id` -> `grievances.id` (`CASCADE`), `department_id` -> `departments.id`, `jurisdiction_id` -> `jurisdictions.id`, `assigned_officer_id` -> `user_profiles.id`, `assigned_by_user_id` -> `user_profiles.id`, `assignment_reason`, `effective_from`, `effective_to` |

### 3.5 `app` Incidents & SLA Calendars (4 Tables)

| Table | Live Rows | PK / Unique | Key Columns & Constraints |
|---|---:|---|---|
| `app.incidents` | 0 | PK `id`; UQ `incident_ref` | `title`, `department_id` -> `departments.id`, `jurisdiction_id` -> `jurisdictions.id`, `status` (`OPEN`/`MONITORING`/`RESOLVED`/`CLOSED`), `severity`, `created_by_user_id` -> `user_profiles.id` |
| `app.incident_grievance_links` | 0 | PK `id`; UQ `(incident_id, grievance_id)` | `incident_id` -> `incidents.id` (`CASCADE`), `grievance_id` -> `grievances.id` (`CASCADE`), `link_status` (`PROPOSED`/`LINKED`/`REJECTED`/`UNLINKED`), `signal_summary` (`jsonb`), `reviewed_by_user_id` -> `user_profiles.id`, `reviewed_at` |
| `app.department_sla_calendars` | 0 | PK `id`; UQ `(department_id, calendar_code, calendar_version)` | `department_id` -> `departments.id` (`CASCADE`), `calendar_code`, `calendar_version`, `timezone` (`Asia/Kolkata`), `working_days` (`smallint[]`, non-empty), `is_24x7_exempt`, `effective_from`, `is_active` |
| `app.holiday_calendars` | 0 | PK `id`; UQ `(calendar_scope, calendar_version, holiday_date)` | `calendar_scope` (`MAHARASHTRA_STATE`), `calendar_version`, `holiday_date`, `holiday_name` |

### 3.6 `app` AI, Workflow, Audit, Outbox & Notifications (8 Tables)

| Table | Live Rows | PK / Unique | Key Columns & Constraints |
|---|---:|---|---|
| `app.workflow_runs` | 0 | PK `id` | `grievance_id` -> `grievances.id` (`SET NULL`), `workflow_name`, `status` (`QUEUED`/`RUNNING`/`WAITING_HUMAN`/`SUCCEEDED`/`FAILED`/`CANCELLED`), `correlation_id`, `started_at`, `completed_at` |
| `app.ai_assessments` | 0 | PK `id` | `grievance_id` -> `grievances.id` (`CASCADE`), `workflow_run_id` -> `workflow_runs.id` (`SET NULL`), `assessment_kind`, `provider_name`, `model_name`, `suggested_category_id` -> `category_master.category_id`, `suggested_priority`, `confidence` (`0..1`), `provenance_refs` (`jsonb`), `safe_summary`, `redaction_verified` (`false`) |
| `app.policy_decisions` | 0 | PK `id` | `grievance_id` -> `grievances.id` (`CASCADE`), `category_id` -> `category_master.category_id`, `policy_version`, `sensitive`, `identity_hiding`, `auto_resolution_allowed`, `requires_human_review`, `decision_outcome`, `decided_by_kind` (`policy_engine`/`officer`/`supervisor`/`admin`), `decided_by_user_id` -> `user_profiles.id`, `reason_code` |
| `app.execution_events` | 0 | PK `event_id`; UQ `seq_id` | `seq_id` (`bigint`), `workflow_run_id` -> `workflow_runs.id` (`CASCADE`), `grievance_id` -> `grievances.id` (`CASCADE`), `event_type`, `schema_version`, `actor_kind`, `actor_id`, `correlation_id`, `causation_id`, `safe_payload` (`jsonb`), `occurred_at` |
| `app.workflow_jobs` | 0 | PK `id`; UQ `idempotency_key` | `job_type`, `grievance_id` -> `grievances.id` (`CASCADE`), `workflow_run_id` -> `workflow_runs.id` (`CASCADE`), `status` (`PENDING`/`LEASED`/`COMPLETED`/`FAILED`/`DEAD_LETTER`), `attempt_count >= 0`, `lease_owner`, `lease_until`, `next_retry_at`, `last_error_code` |
| `app.outbox_events` | 5 | PK `id`; UQ `idempotency_key` | `aggregate_type`, `aggregate_id`, `event_type`, `schema_version`, `correlation_id`, `causation_id`, `actor_kind`, `actor_id`, `safe_payload` (`jsonb`), `delivery_status` (`PENDING`/`PUBLISHED`/`FAILED`), `published_at` |
| `app.audit_events` | 0 | PK `id` | `grievance_id` -> `grievances.id` (`SET NULL`), `actor_user_id` -> `user_profiles.id`, `actor_kind`, `action`, `target_table`, `target_id`, `policy_version`, `outcome`, `safe_metadata` (`jsonb`), `occurred_at` |
| `app.notifications` | 0 | PK `id`; UQ `idempotency_key` | `recipient_user_id` -> `user_profiles.id` (`CASCADE`), `grievance_id` -> `grievances.id` (`CASCADE`), `notification_type`, `template_key`, `safe_message` (`1..1000` chars), `read_at` |

### 3.7 Verified Live Functions & Triggers

- `app.current_actor_id()` (`SECURITY INVOKER`) — extracts `request.jwt.claim.sub` / `auth.uid()`.
- `app.enforce_grievance_category_policy()` (`SECURITY DEFINER`, trigger `trg_enforce_grievance_category_policy` `BEFORE INSERT OR UPDATE ON app.grievances`) — enforces category-derived `department_id`, `is_sensitive`, `identity_hiding`, and `auto_resolution_allowed` invariants.
- `app.handle_new_auth_user()` (`SECURITY DEFINER`) — syncs `auth.users` -> `app.user_profiles` (note: trigger `on_auth_user_created` on `auth.users` exists in `20261127000400` but `information_schema.triggers` query only scanned `app`/`audit`/`source_raw`/`public`).
- `app.provision_staff_assignment(...)` (`SECURITY DEFINER`) — staff assignment helper.
- `public.rls_auto_enable()` (`SECURITY DEFINER`, event trigger) — Supabase platform event trigger.

---

## 4. Objects Found Only in Unapplied Migration Files (`MIGRATION-ONLY`)

These objects exist in `supabase/migrations/` and `supabase/policies/`, **not** on the live database:

1. `20261129000100_c1_evidence_attachments.sql`: alters `app.grievance_attachments`, adds `idx_grievance_attachments_grievance_active`, `app.storage_citizen_owns_grievance(text)`, and policy `grievance_attachments_citizen_soft_delete`.
2. `20261129000200_c8_grievance_communication.sql`: adds `app.grievance_messages`, **`app.grievance_internal_notes`** (`author_role`, `note_body`), trigger `trg_grievance_message_immutable`, and 7 RLS policies.
3. `20261129000300_c9_resolution_feedback_dispute.sql`: adds `app.grievance_resolution_feedback`, `app.grievance_disputes`, 3 validation/immutability triggers, and 5 RLS policies.
4. `20261130000900_app_grievance_correction_requests.sql`: adds `app.grievance_original_snapshots`, `app.grievance_correction_requests`, and 6 RLS policies.
5. `20261130001000_p7_i6_i5_governance.sql`: adds `app.public_rate_limits`, `app.public_security_events`, `app.report_export_jobs`, and 1 RLS policy.
6. `supabase/policies/c1_grievance_evidence_storage_rls.sql`: adds 3 RLS policies on `storage.objects` for bucket `Greviance_uploads`.

---

## 5. Proposed Objects Not Yet Implemented (`PROPOSED` in `docs/db/proposals/*.sql`)

15 SQL proposal files define 13 tables + functions/triggers/policies (all **unapplied**):
- `C2_evidence_derivatives.sql` -> `app.grievance_attachment_derivatives`
- `I1_open311_adapter.sql` -> `app.open311_services`, `app.open311_delivery_audit`
- `I3_notification_outbox.sql` -> `app.notification_outbox`, `app.notification_suppressions`
- `O10_sla_escalations.sql` -> `app.sla_escalations`, `app.emit_sla_escalation()`
- `O12_internal_notes.sql` -> **`app.grievance_internal_notes`** (`note_type`, `note_body` — **CONFLICTS** with C8!)
- `O14_supervisor_decisions.sql` -> policy `grievances_supervisor_review_update` on `app.grievances`
- `O2_staff_directory_and_assign.sql` -> `app.list_department_staff()`
- `O3_supervisor_transitions.sql` -> `app.bump_grievance_version()`, `trg_grievances_bump_version`, policy `grievances_supervisor_update`
- `P1_audit_immutability.sql` -> `app.prevent_audit_mutation()`, `app.append_audit_event()`, `trg_audit_events_immutable`, policy `audit_events_self_actor_select`
- `P3_consent_records.sql` -> `app.consent_records`
- `P4_identity_anonymisation.sql` -> `app.data_disclosure_audit_logs`
- `P5_evidence_redaction.sql` -> `app.evidence_redaction_events`
- `P6_access_hierarchy.sql` -> `app.role_permissions`, `app.staff_provisioning_audit`
- `P8_retention_archival.sql` -> `app.retention_policies`, `app.retention_holds`, `app.retention_execution_logs`
- `V10_operational_replay.sql` -> `app.operational_timeline_snapshots`

---

## 6. Code-Referenced Table with Missing DDL (`MISSING DDL`)

- `app.field_capture_idempotency` is queried by `backend/app/services/field_capture_service.py` (I7 Offline Field-Staff Capture) but has **no** migration in `supabase/migrations/` and **no** proposal in `docs/db/proposals/`.

---

## 7. Data Ownership & Lifecycle Summary

- **Auth & Identity:** `auth.users` -> `app.user_profiles` (1:1, citizen/staff base identity) -> `app.staff_assignments` (department/jurisdiction/role authorization).
- **Citizen Privacy Split:** Public/operational fields live in `app.grievances` (`public_summary`, `broad_taluka`, `broad_locality`); raw PII and complaint narrative live in `app.grievance_private_details` (1:1); precise coordinates live in `app.grievance_locations` (1:1) with consent/confirmation check constraint.
- **Operational Lifecycle:** `DRAFT` -> `SUBMITTED` -> `TRIAGE_PENDING` / `NEEDS_CLARIFICATION` -> `ASSIGNED` -> `IN_PROGRESS` -> `RESOLUTION_PENDING_REVIEW` -> `RESOLVED` -> `REOPENED` -> `CLOSED`, tracked append-only in `app.grievance_status_history` and `app.grievance_assignments`.
- **AI & Workflow Backbone (Live, Empty):** `app.workflow_runs` -> `app.workflow_jobs` / `app.execution_events` / `app.ai_assessments` + `app.policy_decisions` + `app.audit_events` + `app.outbox_events` + `app.notifications`.
