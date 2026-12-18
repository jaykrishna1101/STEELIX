# LokSuno — Database Implementation & Supabase Deployment Report

**Date:** 2026-11-30  
**Repository:** `hackfusion-grievance-platform`  
**Branch:** `integration-loksuno-consolidation`  

---

## 1. Project Identity & Final Migration HEAD

- **Supabase Project Ref:** `derkqrxjvjwyhkpbugsf` (`PostgreSQL 17.12`, `ap-south-1`, `aws-1-ap-south-1.pooler.supabase.com:5432`)
- **Starting Git HEAD:** `911d13c27d872322a2998be73ab89041e282b86a`
- **Final Migration Version:** `20261201000700` (`field_capture_idempotency_i7`)

---

## 2. Database Backup Details

- **Pre-deployment Backup Created:** `pre_deploy_backup_20261130.json` (`2,095,348` bytes, stored in local agent scratch directory outside the Git repository; no credentials stored).
- **Backed-up Scope:** All `app`, `source_raw`, and `supabase_migrations` base tables and row contents prior to migration push (`800` historical grievances, `20` departments, `30` categories, `16` jurisdictions, `320` department-jurisdictions, `36` import batches, `2` user profiles, `1` grievance, `5` outbox events, `8` baseline migrations).

---

## 3. Migration Files Created

Seven new ordered migrations (`20261201000100`–`20261201000700`) were created in `supabase/migrations/` following `20261130001000_p7_i6_i5_governance.sql`:

1. `20261201000100_evidence_storage_c2_p5.sql` — Enforces private bucket MIME/size rules on `Greviance_uploads`, applies the 3 `storage.objects` RLS policies (`c1_evidence_owner_insert`, `c1_evidence_owner_select`, `c1_evidence_owner_delete`), and creates `app.grievance_attachment_derivatives` (C2) + `app.evidence_redaction_events` (P5) with `SELECT` and `INSERT` RLS policies.
2. `20261201000200_reconcile_internal_notes_c8_o12.sql` — Reconciles `app.grievance_internal_notes` with both `author_role` (default `'officer'`) and `note_type` (default `'INVESTIGATION'`), adds `idx_internal_notes_grievance_created`, and applies canonical staff-only RLS (`officer`, `supervisor`, `admin`).
3. `20261201000300_audit_consent_privacy_access_p1_p3_p4_p6_p8.sql` — Implements P1 (`prevent_audit_mutation()`, `trg_audit_events_immutable`, `append_audit_event()`, `audit_events_self_actor_select`), P3 (`app.consent_records`), P4 (`app.data_disclosure_audit_logs` + `INSERT` policy), P6 (`app.role_permissions`, `app.staff_provisioning_audit`), and P8 (`app.retention_policies`, `app.retention_holds`, `app.retention_execution_logs` + staff RLS policy).
4. `20261201000400_staff_ops_supervisor_o2_o3_o14.sql` — Implements O2 (`app.list_department_staff()`, `GRANT UPDATE (effective_to)` on `app.grievance_assignments`) and reconciles O3 + O14 (`app.bump_grievance_version()`, `trg_grievances_bump_version`, unified `grievances_supervisor_update` policy for `supervisor` and `admin`).
5. `20261201000500_sla_replay_open311_o10_v10_i1.sql` — Implements O10 (`app.sla_escalations`, `app.emit_sla_escalation()`), V10 (`app.operational_timeline_snapshots`), and I1 (`app.open311_services`, `app.open311_delivery_audit`).
6. `20261201000600_notification_outbox_i3.sql` — Implements I3 (`app.notification_outbox`, `app.notification_suppressions`) as a dedicated email dispatch/suppression queue separate from `app.outbox_events` (domain event bus).
7. `20261201000700_field_capture_idempotency_i7.sql` — Creates `app.field_capture_idempotency` matching `backend/app/services/field_capture_service.py`, adds actor-scoped RLS, and grants narrow `UPDATE (title, public_summary, broad_locality, version)` on `app.grievances` with `grievances_field_capture_owner_update` for `OVERWRITE_WITH_CLIENT` conflict resolution.

---

## 4. Conflicts Reconciled

- **C8 vs O12 (`app.grievance_internal_notes`):** Reconciled `author_role` (C8) and `note_type` (O12) onto one canonical table with defaults so both `communication_service.py` and `internal_notes/service.py` succeed.
- **I3 (`app.notification_outbox`) vs `app.outbox_events`:** Kept separate because `app.outbox_events` is the domain event bus (`aggregate_type`, `event_type`, `safe_payload`, `PUBLISHED`), whereas `app.notification_outbox` + `app.notification_suppressions` manage email-specific rendering, exponential backoff retries, and recipient suppression.
- **O3 vs O14 Supervisor Policies:** Unified into `grievances_supervisor_update` (`supervisor` and `admin` on non-sensitive grievances within department/jurisdiction scope) paired with `trg_grievances_bump_version`.
- **Missing Proposal Policies:** Added `INSERT` RLS policies to `app.grievance_attachment_derivatives` (C2), `app.evidence_redaction_events` (P5), `app.data_disclosure_audit_logs` (P4), and `FOR ALL` staff RLS policy to `app.retention_execution_logs` (P8).
- **Missing I7 DDL:** Created `app.field_capture_idempotency` from `field_capture_service.py`.

---

## 5. Tests & Validation Completed

- **Backend `pytest -q`:** `205 passed, 13 skipped, 4 warnings in 70.00s` (run prior to deployment; 13 skipped require live DB integration harness).
- **Supabase Migration Preview:** `npx --yes supabase db push --dry-run --db-url ...` exited `0`, listing the exact 12 pending migrations (`seeds: []`, `roles: []`).
- **Supabase Migration Deployment:** `npx --yes supabase db push --yes --remote=...` exited `0`, applying all 12 migrations cleanly.

---

## 6. Exact Deployed Migration Versions (20 Total)

- Baseline (`20261127000100`–`20261127000800`): 8 migrations
- Feature migrations (`20261129000100`, `20261129000200`, `20261129000300`, `20261130000900`, `20261130001000`): 5 migrations
- Reconciled consolidation migrations (`20261201000100`–`20261201000700`): 7 migrations

---

## 7. Live Schema Verification Results

- **Tables:** `55` base tables verified across `app` and `source_raw`.
- **Functions & Triggers:** `14` functions and `9` triggers verified in `app` (including `trg_audit_events_immutable`, `trg_grievances_bump_version`, `trg_grievance_message_immutable`, `trg_enforce_grievance_category_policy`).
- **Reconciled Tables Verified:** `app.grievance_internal_notes` has both `author_role` and `note_type`; `app.field_capture_idempotency` has all 9 expected columns.

---

## 8. RLS & Storage Verification

- **Table RLS:** All `55` tables in `app` and `source_raw` have `rls=True`.
- **Runtime RLS Test (`DATABASE_URL` / `hackfusion_app` -> `SET LOCAL ROLE authenticated`):**
  - Authenticated as existing citizen: `grievances_visible=1`, `departments=20`, `internal_notes_visible=0`.
  - Authenticated as unrelated user UUID: `grievances_visible=0`.
- **Storage Bucket `Greviance_uploads`:** `public=False`, `file_size_limit=10485760`, `allowed_mime_types=['image/jpeg', 'image/png', 'image/webp', 'application/pdf']`.
- **Storage RLS (`storage.objects`):** 3 policies active (`c1_evidence_owner_insert`, `c1_evidence_owner_select`, `c1_evidence_owner_delete`).

---

## 9. Preserved Data Checks

- `auth.users`: `2` | `app.user_profiles`: `2`
- `app.grievances`: `1` | `app.grievance_private_details`: `1` | `app.grievance_locations`: `1` | `app.grievance_status_history`: `1`
- `app.departments`: `20` | `app.category_master`: `30` | `app.jurisdictions`: `16` | `app.department_jurisdictions`: `320`
- `app.historical_grievances`: `800` | `app.outbox_events`: `5` (`PENDING`)

---

## 10. Operational Readiness

- `app.staff_assignments`: `0` rows (no officers, supervisors, or admins provisioned yet — left unseeded intentionally).
- `app.department_sla_calendars`: `0` rows; `app.holiday_calendars`: `0` rows.
- `app.jurisdictions.boundary`: `0` of `16` populated (OSM boundary import not yet run on live DB).
- `app.historical_embeddings`: `0` rows.
- `app.outbox_events`: `5` `PENDING` (`grievance.submitted`) — no background outbox worker is currently consuming them.
- **Evidence Storage:** Ready (`Greviance_uploads` private, MIME-restricted, RLS-protected).

---

## 11. Remaining Blockers

1. Provision real staff accounts in `app.staff_assignments` via `app.provision_staff_assignment(...)` (cannot be fabricated).
2. Seed `app.department_sla_calendars`, `app.holiday_calendars`, and `app.role_permissions` with verified operational values.
3. Run OSM taluka boundary import into `app.jurisdictions.boundary` when ready.

---

## 12. Database-Ready vs Runtime-Ready Features

- **Database-Ready & Runtime-Ready (for Citizen Flows & Evidence):** Citizen portal (C1, C4, C8, C9, C11, C12), Correction Requests, Public Transparency/API/Exports (P7, I6, I5), Consent (P3), Audit Immutability (P1).
- **Database-Ready but Awaiting Staff Provisioning / Seed Data / Workers:** Officer & Supervisor Operations (O1–O15, I7 offline sync, V10 replay, P4/P5/P6/P8) require real `app.staff_assignments` rows; SLA escalation & Email Outbox (O10, I3) require scheduled worker/cron execution; `app.outbox_events` requires an active event consumer.
