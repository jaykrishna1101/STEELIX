# LokSuno — Consolidated Database Migration Inventory

- **Integration Branch:** `integration-loksuno-consolidation`
- **Safety Constraint:** **NO migrations were applied to hosted Supabase.** This inventory distinguishes baseline migrations, feature-branch migrations, storage policies, and Developer B SQL proposals.

---

## 1. Consolidated Migration & Policy Inventory

| Order | File Path | Source / Feature | Status in Integration | Hosted Supabase Status | Notes / Dependencies |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `supabase/migrations/20261127000100_extensions_and_schemas.sql` | Baseline (`origin/master`) | Merged | Applied (baseline) | `extensions.postgis`, `extensions.vector`, `source_raw`, `app` schemas |
| 2 | `supabase/migrations/20261127000200_source_raw_tables.sql` | Baseline (`origin/master`) | Merged | Applied (baseline) | Raw HackFusion reference tables |
| 3 | `supabase/migrations/20261127000300_app_reference_tables.sql` | Baseline (`origin/master`) | Merged | Applied (baseline) | `departments`, `category_master`, `jurisdictions`, `historical_grievances` |
| 4 | `supabase/migrations/20261127000400_app_users_and_staff.sql` | Baseline (`origin/master`) | Merged | Applied (baseline) | `user_profiles`, `staff_assignments`, auth triggers |
| 5 | `supabase/migrations/20261127000500_app_grievances_and_privacy.sql` | Baseline (`origin/master`) | Merged | Applied (baseline) | `grievances`, `grievance_locations`, `grievance_status_history` |
| 6 | `supabase/migrations/20261127000600_app_incidents_and_sla.sql` | Baseline (`origin/master`) | Merged | Applied (baseline) | `incidents`, `department_sla_calendars`, `holiday_calendars` |
| 7 | `supabase/migrations/20261127000700_app_ai_workflow_audit_notifications.sql` | Baseline (`origin/master`) | Merged | Applied (baseline) | `audit_events`, `grievance_attachments`, `notifications` |
| 8 | `supabase/migrations/20261127000800_indexes_grants_and_rls.sql` | Baseline (`origin/master`) | Merged | Applied (baseline) | RLS policies, GiST indexes, least-privilege grants |
| 9 | `supabase/migrations/20261129000100_c1_evidence_attachments.sql` | Dev A (`C1`) | Merged into integration | **Prepared (Not Applied)** | Evidence metadata constraints & RLS |
| 10 | `supabase/policies/c1_grievance_evidence_storage_rls.sql` | Dev A (`C1`) | Merged into integration | **Prepared (Not Applied)** | Private Storage bucket `Greviance_uploads` RLS |
| 11 | `supabase/migrations/20261129000200_c8_grievance_communication.sql` | Dev A (`C8`) | Merged into integration | **Prepared (Not Applied)** | `grievance_messages` thread & RLS |
| 12 | `supabase/migrations/20261129000300_c9_resolution_feedback_dispute.sql` | Dev A (`C9`) | Merged into integration | **Prepared (Not Applied)** | `grievance_resolution_feedback`, `grievance_disputes` & RLS |
| 13 | `supabase/migrations/20261130000900_app_grievance_correction_requests.sql` | Dev A (`P9`) | Merged into integration | **Prepared (Not Applied)** | `grievance_correction_requests` & original-submission snapshot |
| 14 | `supabase/migrations/20261130001000_p7_i6_i5_governance.sql` | Phase 5 (`P7/I6/I5`) | Merged into integration | **Prepared (Not Applied)** | `public_rate_limits`, `public_security_events`, `report_export_jobs` + RLS |

---

## 2. Developer B SQL Proposals (`docs/db/proposals/`)

Developer B delivered schema extensions as SQL proposals requiring DB steward review and promotion into versioned `supabase/migrations/` before applying to hosted Supabase:

| Proposal File | Feature | Target Capability | Hosted Status |
| :--- | :--- | :--- | :--- |
| `docs/db/proposals/P1_audit_immutability.sql` | `P1` | `app.append_audit_event(...)` `SECURITY DEFINER` writer & immutability triggers | **Prepared Proposal (Not Applied)** |
| `docs/db/proposals/P3_consent_records.sql` | `P3` | Explicit consent records table & RLS | **Prepared Proposal (Not Applied)** |
| `docs/db/proposals/O2_staff_directory_and_assign.sql` | `O2` | Staff directory & single-grievance assignment support | **Prepared Proposal (Not Applied)** |
| `docs/db/proposals/O3_supervisor_transitions.sql` | `O3` | Canonical status transition & supervisor override support | **Prepared Proposal (Not Applied)** |

---

## 3. Version & Dependency Verification

- **Unique Versions:** All 12 `supabase/migrations/*.sql` files have strictly unique, monotonically increasing timestamps (`20261127000100` through `20261130000900`). No version collisions exist.
- **Fail-Closed Runtime Behaviour:** Until migrations `9`–`13` and Developer B proposals `P1/P3/O2/O3` are reviewed and applied to hosted Supabase, the integrated backend gracefully falls back (`P1` `allow_unprovisioned_fallback=True`) or fails closed without exposing unverified capabilities.
- **I7 Idempotency:** `I7` reuses existing `app.grievances` and `app.staff_assignments` without requiring an unapplied schema change.
