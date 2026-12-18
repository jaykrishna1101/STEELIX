# LokSuno — Phase 0: Complete Database & Schema Audit Report

**Audit Date:** 2026-11-30  
**Scope:** Read-only verification of repository SQL/codebase and live hosted Supabase PostgreSQL database.  
**Classification Labels:** `VERIFIED` | `MISSING` | `PROPOSED` | `CONFLICT` | `UNVERIFIED`  

---

## 1. Repository & Branch Verification

- **[VERIFIED]** Active branch: `integration-loksuno-consolidation`
- **[VERIFIED]** HEAD SHA: `911d13c27d872322a2998be73ab89041e282b86a` (`docs(consolidation): add final feature consolidation report`)
- **[VERIFIED]** Working tree: clean (`git status --short` empty).
- **[VERIFIED]** Final consolidation report inspected: `docs/reports/final-feature-consolidation-report.md`.
- **[VERIFIED]** `master` was not switched to or modified.

---

## 2. Supabase Project Identity Verification

- **[VERIFIED]** Linked project ref in `supabase/.temp/project-ref` and `.env` (`SUPABASE_PROJECT_REF`): `derkqrxjvjwyhkpbugsf`.
- **[VERIFIED]** `SUPABASE_URL`: `https://derkqrxjvjwyhkpbugsf.supabase.co`.
- **[VERIFIED]** `DATABASE_URL`: connects as `hackfusion_app.derkqrxjvjwyhkpbugsf` on `aws-1-ap-south-1.pooler.supabase.com:5432/postgres` (`NOSUPERUSER`, `NOBYPASSRLS`, member of `anon` and `authenticated`).
- **[VERIFIED]** `SUPABASE_MIGRATION_DATABASE_URL`: connects as `postgres.derkqrxjvjwyhkpbugsf` on `aws-1-ap-south-1.pooler.supabase.com:5432/postgres` (`PostgreSQL 17.12`).

---

## 3. Actual Live Database Status

- **[VERIFIED]** Only the **8 baseline migrations** (`20261127000100`–`20261127000800`) are recorded in `supabase_migrations.schema_migrations`.
- **[VERIFIED]** Live table count: **30 base tables** (`26` in `app`, `4` in `source_raw`).
- **[VERIFIED]** Extensions enabled: `postgis` (`3.3.7`), `vector` (`0.8.2`), `pgcrypto` (`1.3`), `uuid-ossp` (`1.1`), `pg_stat_statements` (`1.11`), `supabase_vault` (`0.3.2`).
- **[VERIFIED]** Live row counts (aggregate):
  - `source_raw.import_batches`: `36`, `raw_department_directory`: `20`, `raw_category_master`: `30`, `raw_grievance_history`: `800`.
  - `app.departments`: `20`, `app.jurisdictions`: `16` (**0** with `boundary IS NOT NULL`), `app.department_jurisdictions`: `320` (uniform 20×16 synthetic mapping), `app.category_master`: `30`, `app.historical_grievances`: `800`.
  - `app.historical_embeddings`: `0`.
  - `auth.users`: `2`, `app.user_profiles`: `2`, `app.staff_assignments`: `0`.
  - `app.grievances`: `1` (`SUBMITTED`), `app.grievance_private_details`: `1`, `app.grievance_locations`: `1`, `app.grievance_status_history`: `1`.
  - `app.outbox_events`: `5` (all `grievance.submitted`, `PENDING`).
  - `app.ai_assessments`, `app.workflow_runs`, `app.workflow_jobs`, `app.execution_events`, `app.policy_decisions`, `app.audit_events`, `app.notifications`, `app.incidents`, `app.incident_grievance_links`, `app.department_sla_calendars`, `app.holiday_calendars`, `app.grievance_attachments`, `app.grievance_assignments`: `0`.

---

## 4. Complete Schema Inventory

See [LOKSUNO_ACTUAL_SCHEMA.md](./LOKSUNO_ACTUAL_SCHEMA.md) for the complete column-level inventory, constraints, functions, triggers, and Mermaid ER diagram distinguishing `VERIFIED`, `MIGRATION-ONLY`, `PROPOSED`, and `MISSING DDL` objects.

---

## 5. Migration Reconciliation

### 5.1 `supabase/migrations` (13 Files) & `supabase/policies` (1 File)

| File | Purpose | Expected Objects | In `schema_migrations`? | Live Status | Missing / Conflicting | Dependencies | Manual Review? |
|---|---|---|---|---|---|---|---|
| `20261127000100_extensions_and_schemas.sql` | Extensions & schemas | `extensions`, `source_raw`, `app`, `postgis`, `vector` | Yes | `VERIFIED` | None | None | No |
| `20261127000200_source_raw_tables.sql` | Raw CSV staging | 4 `source_raw.*` tables | Yes | `VERIFIED` | None | `000100` | No |
| `20261127000300_app_reference_tables.sql` | Departments, jurisdictions, categories, history, embeddings | 6 `app.*` reference tables | Yes | `VERIFIED` | `jurisdictions.boundary` & `historical_embeddings` empty | `000200` | No |
| `20261127000400_app_users_and_staff.sql` | Profiles & staff assignments | `user_profiles`, `staff_assignments`, `handle_new_auth_user`, `provision_staff_assignment` | Yes | `VERIFIED` | 0 rows in `staff_assignments` | `000300`, `auth.users` | No |
| `20261127000500_app_grievances_and_privacy.sql` | Core grievances, privacy, location, attachments, history, assignments | 6 `app.*` tables, `enforce_grievance_category_policy` | Yes | `VERIFIED` | None | `000300`, `000400` | No |
| `20261127000600_app_incidents_and_sla.sql` | Incidents & SLA calendars | `incidents`, `incident_grievance_links`, `department_sla_calendars`, `holiday_calendars` | Yes | `VERIFIED` | SLA/holiday tables empty (0 rows) | `000300`, `000500` | No |
| `20261127000700_app_ai_workflow_audit_notifications.sql` | AI, workflow, audit, outbox, notifications | 8 `app.*` tables | Yes | `VERIFIED` | 0 rows except 5 `PENDING` outbox events | `000500` | No |
| `20261127000800_indexes_grants_and_rls.sql` | Indexes, grants, RLS policies | 22 indexes, `current_actor_id()`, 40 policies, RLS on 30 tables | Yes | `VERIFIED` | None | `000100`–`000700` | No |
| `20261129000100_c1_evidence_attachments.sql` | C1 attachment hardening | Alter `grievance_attachments`, `storage_citizen_owns_grievance()`, 1 policy, 1 index | **No** | `MISSING` | All objects missing on live DB | `000500`, `000800` | **Yes** |
| `20261129000200_c8_grievance_communication.sql` | C8 messages & internal notes | `grievance_messages`, `grievance_internal_notes` (`author_role`), trigger, 7 policies | **No** | `MISSING` | **CONFLICT** with `O12_internal_notes.sql` on `app.grievance_internal_notes` | `000400`, `000500`, `000800` | **Yes** |
| `20261129000300_c9_resolution_feedback_dispute.sql` | C9 feedback & disputes | `grievance_resolution_feedback`, `grievance_disputes`, 3 triggers, 5 policies | **No** | `MISSING` | All objects missing on live DB | `000400`, `000500`, `000800` | **Yes** |
| `20261130000900_app_grievance_correction_requests.sql` | Citizen correction requests | `grievance_original_snapshots`, `grievance_correction_requests`, 6 policies | **No** | `MISSING` | All objects missing on live DB | `000400`, `000500`, `000800` | **Yes** |
| `20261130001000_p7_i6_i5_governance.sql` | P7/I6/I5 rate limits, security events, export jobs | `public_rate_limits`, `public_security_events`, `report_export_jobs`, 1 policy | **No** | `MISSING` | All objects missing on live DB | `000400`, `000800` | **Yes** |
| `supabase/policies/c1_grievance_evidence_storage_rls.sql` | Storage bucket RLS | 3 policies on `storage.objects` for `Greviance_uploads` | N/A | `MISSING` | 0 policies on `storage.objects` in live DB | `20261129000100` | **Yes** |

### 5.2 `docs/db/proposals` (15 Files — All `PROPOSED`, Unapplied)

| Proposal File | Purpose | Proposed Objects | Live Status | Conflicts / Notes |
|---|---|---|---|---|
| `C2_evidence_derivatives.sql` | Safe image derivatives | `app.grievance_attachment_derivatives` + policy | `PROPOSED` | Depends on `grievance_attachments` |
| `I1_open311_adapter.sql` | Open311 service map & audit | `app.open311_services`, `app.open311_delivery_audit` | `PROPOSED` | Depends on `departments`, `grievances` |
| `I3_notification_outbox.sql` | Email/SMS outbox & suppressions | `app.notification_outbox`, `app.notification_suppressions` | `PROPOSED` | Overlaps conceptually with `app.outbox_events` |
| `O10_sla_escalations.sql` | SLA escalation log & emitter | `app.sla_escalations`, `app.emit_sla_escalation()` | `PROPOSED` | Depends on `grievances`, `departments` |
| `O12_internal_notes.sql` | O12 officer internal notes | `app.grievance_internal_notes` (`note_type`) + 2 policies | `CONFLICT` | **CONFLICT** with `20261129000200_c8_grievance_communication.sql` (`author_role` vs `note_type`, incompatible policies) |
| `O14_supervisor_decisions.sql` | Supervisor review update policy | Policy `grievances_supervisor_review_update` on `app.grievances` | `PROPOSED` | Must check column `UPDATE` grants on `app.grievances` |
| `O2_staff_directory_and_assign.sql` | Department staff lookup | `app.list_department_staff()` | `PROPOSED` | Depends on `staff_assignments` |
| `O3_supervisor_transitions.sql` | Version bump & supervisor update | `app.bump_grievance_version()`, trigger, policy | `PROPOSED` | Overlaps with `O14_supervisor_decisions.sql` on `grievances` UPDATE policy |
| `P1_audit_immutability.sql` | Immutable audit guard | `prevent_audit_mutation()`, `append_audit_event()`, trigger, policy | `PROPOSED` | Live `app.audit_events` currently has no immutability trigger |
| `P3_consent_records.sql` | Consent ledger | `app.consent_records` + 3 policies | `PROPOSED` | Depends on `user_profiles` |
| `P4_identity_anonymisation.sql` | Identity disclosure audit | `app.data_disclosure_audit_logs` + policy | `PROPOSED` | Depends on `grievances`, `user_profiles` |
| `P5_evidence_redaction.sql` | Evidence redaction audit | `app.evidence_redaction_events` + policy | `PROPOSED` | Depends on `grievance_attachments` |
| `P6_access_hierarchy.sql` | RBAC permission matrix & provisioning audit | `app.role_permissions`, `app.staff_provisioning_audit` | `PROPOSED` | Depends on `user_profiles`, `departments` |
| `P8_retention_archival.sql` | Retention policies, holds, logs | `app.retention_policies`, `app.retention_holds`, `app.retention_execution_logs` | `PROPOSED` | Depends on `grievances`, `departments` |
| `V10_operational_replay.sql` | Replay timeline snapshots | `app.operational_timeline_snapshots` + policy | `PROPOSED` | Depends on `grievances`, `user_profiles` |

### 5.3 Duplicate / Ordering / Missing DDL Issues

1. **[CONFLICT] `app.grievance_internal_notes` Collision (C8 vs O12):**
   - `20261129000200_c8_grievance_communication.sql` defines `author_role` (`officer`/`supervisor`/`admin`) without `note_type`.
   - `docs/db/proposals/O12_internal_notes.sql` defines `note_type` (`INVESTIGATION`/`SUPERVISOR_GUIDANCE`/`ESCALATION`/`HANDOFF`) without `author_role`.
   - Both use `CREATE TABLE IF NOT EXISTS`, so whichever runs second silently fails to add its column. Must be unified into one schema before applying.
2. **[MISSING] Unbacked Code Reference (`app.field_capture_idempotency`):**
   - `backend/app/services/field_capture_service.py` queries `app.field_capture_idempotency`, which has **no** migration and **no** SQL proposal.
3. **[CONFLICT] Migration Naming/Ordering:**
   - `20261129000100`–`20261129000300` (C1, C8, C9) and `20261130000900`–`20261130001000` (corrections, P7/I6/I5) are unapplied; `docs/db/proposals/*.sql` are unnumbered.

---

## 6. RLS and Permission Findings

- **[VERIFIED]** All 30 live tables have `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` (`enabled=true, force=true`).
- **[VERIFIED]** `hackfusion_app` has `NOSUPERUSER`, `NOBYPASSRLS`, and membership in `anon` and `authenticated`, matching `open_rls_transaction()` in `backend/app/core/database.py`.
- **[VERIFIED]** Column-level `UPDATE` grants on `app.grievances` for `authenticated` are restricted to `assigned_officer_id`, `closed_at`, `resolved_at`, `status`, `updated_at`.
  - **Risk:** If future supervisor/AI/correction workflows update `department_id`, `jurisdiction_id`, `priority`, `category_id`, `version`, or `sla_due_at` as `authenticated`, those `UPDATE` statements will fail with `permission denied` unless column grants are expanded or performed via `SECURITY DEFINER`.
- **[VERIFIED]** `app.audit_events` on the live DB has `SELECT` grant and `audit_events_scoped_select` policy only; **no** `INSERT` grant or `append_audit_event()` function exists yet on live DB (`P1_audit_immutability.sql` is unapplied).
- **[MISSING]** Storage RLS policies (`c1_grievance_evidence_storage_rls.sql`) and `app.storage_citizen_owns_grievance(text)` are missing on live DB.

---

## 7. Storage and Evidence Findings

- **[VERIFIED]** Live bucket `Greviance_uploads` exists (`public=false`, `file_size_limit=10485760`), matching `EVIDENCE_STORAGE_BUCKET=Greviance_uploads` in `.env` and `config.py`.
- **[CONFLICT / GAP]** Live bucket `allowed_mime_types` is `NULL` (unrestricted at bucket level), whereas `c1_grievance_evidence_storage_rls.sql` expects `image/jpeg`, `image/png`, `image/webp`, `application/pdf`.
- **[MISSING]** `storage.objects` has **0** RLS policies for `Greviance_uploads` on live DB.
- **[PROPOSED]** `app.grievance_attachment_derivatives` (C2) and `app.evidence_redaction_events` (P5) are unapplied proposals.

---

## 8. Data Integrity Issues

1. **[VERIFIED]** `app.jurisdictions` has 16 Nanded taluka rows, all with `boundary = NULL` (OSM boundaries not imported on live DB).
2. **[VERIFIED]** `app.department_jurisdictions` has 320 uniform rows (20 departments × 16 talukas) — synthetic baseline data, not verified service-area polygons.
3. **[VERIFIED]** `app.staff_assignments` has **0 rows** — no officers, supervisors, or admins are provisioned in the live DB.
4. **[VERIFIED]** `app.department_sla_calendars` and `app.holiday_calendars` have **0 rows** — SLA calendar calculation cannot rely on live DB calendar rows yet.
5. **[VERIFIED]** `app.outbox_events` has **5 `PENDING` rows** (`grievance.submitted`) with no active worker draining them.

---

## 9. Missing or Incomplete Database Objects

- **Unapplied Migrations (5):** C1 (`20261129000100`), C8 (`20261129000200`), C9 (`20261129000300`), Correction Requests (`20261130000900`), P7/I6/I5 Governance (`20261130001000`).
- **Unapplied Storage RLS (1):** `supabase/policies/c1_grievance_evidence_storage_rls.sql`.
- **Unapplied Proposals (15):** `docs/db/proposals/*.sql`.
- **Missing DDL (1):** `app.field_capture_idempotency` (required by `field_capture_service.py`).

---

## 10. AI-Layer Reuse Opportunities (No Implementation Yet)

| AI Capability | Existing Tables / Services | Status | Assessment & Notes |
|---|---|---|---|
| **AI citizen intake** | `app.grievances`, `app.grievance_private_details`, `citizen_service.py`, `app.workflow_runs` | **Reusable** | `grievance_private_details.confirmed_structured_draft` (`jsonb`) and `raw_complaint_text` already separate raw intake from public summary. |
| **Conversational grievance drafting** | `app.grievance_private_details.confirmed_structured_draft`, `app.workflow_runs` | **Needs extension** | `grievances` supports `DRAFT` status, but multi-turn chat state/session turns before grievance row creation are not yet modeled (could extend `workflow_runs` or `execution_events`, or add a lightweight intake session table if pre-grievance drafts are needed). |
| **Department & jurisdiction recommendation** | `app.category_master`, `app.departments`, `app.jurisdictions`, `app.ai_assessments` | **Reusable** | `ai_assessments.suggested_category_id` FK -> `category_master` + trigger `enforce_grievance_category_policy` enforces dept/sensitivity mapping. Note: `department_jurisdictions` is uniform synthetic data. |
| **Priority recommendation** | `app.ai_assessments.suggested_priority`, `app.category_master.default_priority`, `app.policy_decisions` | **Reusable** | `ai_assessments` already has `suggested_priority` (`CRITICAL`/`HIGH`/`MEDIUM`/`LOW`), `confidence`, and `provenance_refs`. |
| **Duplicate / related grievance detection** | `app.historical_grievances` (800 rows), `app.historical_embeddings` (`vector`, 0 rows), `app.incidents`, `app.incident_grievance_links` | **Needs extension** | `pgvector` (`0.8.2`) and `historical_embeddings` exist live, but `historical_embeddings` has 0 rows and no live-grievance embedding table/column exists yet for active-to-active duplicate detection. |
| **Evidence understanding** | `app.grievance_attachments`, `app.grievance_attachment_derivatives` (`PROPOSED`), `app.ai_assessments` | **Needs extension** | Metadata & `scan_status` exist; `ai_assessments` has `assessment_kind` + `safe_summary`, but C1/C2 migrations and storage RLS are unapplied and no OCR/vision extraction fields exist yet. |
| **Officer assistance** | `app.ai_assessments`, `app.grievance_internal_notes` (`MIGRATION-ONLY`/`CONFLICT`), `app.grievance_messages` (`MIGRATION-ONLY`) | **Needs extension** | `ai_assessments.safe_summary` can store officer briefs; C8/O12 `grievance_internal_notes` conflict must be resolved and applied first. |
| **Citizen follow-ups** | `app.grievance_messages` (`MIGRATION-ONLY`), `app.notifications`, `app.outbox_events` | **Needs extension** | `notifications` and `outbox_events` exist live; `grievance_messages` (`SYSTEM` sender) is in unapplied C8 migration. |
| **SLA monitoring** | `app.grievances.sla_due_at`, `app.department_sla_calendars`, `app.holiday_calendars`, `app.sla_escalations` (`PROPOSED`) | **Needs extension** | Schema exists, but `department_sla_calendars` & `holiday_calendars` have 0 rows and `O10_sla_escalations.sql` is unapplied. |
| **Human handoff** | `app.workflow_runs` (`WAITING_HUMAN`), `app.policy_decisions` (`requires_human_review`), `app.grievance_assignments` | **Reusable** | `workflow_runs` explicitly models `WAITING_HUMAN`, and `policy_decisions` models `requires_human_review` and `chk_grievance_sensitive_no_auto_resolve`. |
| **AI action auditing** | `app.execution_events`, `app.audit_events`, `app.policy_decisions`, `P1_audit_immutability.sql` (`PROPOSED`) | **Reusable (needs P1)** | `execution_events` (`seq_id`, `correlation_id`, `causation_id`, `actor_kind='agent'`) and `audit_events` exist live; apply `P1_audit_immutability.sql` for tamper-evidence. |
| **Multilingual voice interaction** | `app.user_profiles.preferred_language`, `app.grievances.preferred_language` (`en`/`hi`/`mr`) | **Missing (schema) / Partial (config)** | `.env` has `SPEECH_PROVIDER`/`SPEECH_API_KEY`, and `en`/`hi`/`mr` language fields exist, but no voice transcript, audio metadata, or TTS/STT session storage exists in DB. |

---

## 11. Recommended Schema Extensions (Clearly Marked as PROPOSALS)

> **PROPOSAL ONLY — Do not apply without review.**

1. **Unify & Fold Unapplied Work:** Resolve the C8 vs O12 `app.grievance_internal_notes` schema conflict (include both `author_role` and `note_type`), add DDL for `app.field_capture_idempotency`, and promote the 15 `docs/db/proposals/*.sql` files into ordered timestamped migrations.
2. **Active Grievance Embeddings (`PROPOSED`):** Add `app.grievance_embeddings` (`grievance_id`, `model_name`, `model_version`, `dimensions`, `embedding vector`, `content_sha256`) alongside populating `app.historical_embeddings` for pgvector duplicate/cluster detection.
3. **Pre-Submission Conversational Intake (`PROPOSED`):** If citizens converse with an AI agent *before* a `grievances` row exists, add `app.ai_intake_sessions` (`id`, `user_id`, `preferred_language`, `channel`, `draft_payload jsonb`, `status`, `converted_grievance_id`).

---

## 12. Blockers Requiring Manual Action

1. **Apply Pending Migrations:** The 5 unapplied `supabase/migrations/` files (`20261129000100`–`20261130001000`), `supabase/policies/c1_grievance_evidence_storage_rls.sql`, and reconciled `docs/db/proposals/*.sql` must be reviewed and applied to `derkqrxjvjwyhkpbugsf` before backend features C1, C8, C9, I5/I6/P7, O9–O14, P1–P8, I1, I3, V10, and I7 can run against live DB.
2. **Resolve C8 vs O12 Conflict:** Unify `app.grievance_internal_notes` before running migrations.
3. **Create Missing `app.field_capture_idempotency` Migration:** Required for I7 offline sync.
4. **Provision Staff & Seed Calendars/Boundaries:** Populate `app.staff_assignments`, `app.department_sla_calendars`, `app.holiday_calendars`, and `app.jurisdictions.boundary` on the live DB, and restrict `Greviance_uploads` `allowed_mime_types`.
