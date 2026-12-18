# LokSuno â€” Hosted Supabase Update Readiness Report

- **Branch:** `redesign` (HEAD: `c0f460d89c4f324576b0a95be3e12c2d1669a3c7`, **not pushed**)
- **Date:** 2026-12-13
- **Audit Mode:** Strictly read-only (`default_transaction_read_only=on`) against live hosted PostgreSQL `17.12` (`postgres`, connected role `hackfusion_app`). Zero hosted writes, zero `.env` changes, zero credentials exposed.
- **Final Recommendation:** **`GO WITH DOCUMENTED EXCEPTIONS` (for controlled migration execution once backup/PITR is confirmed by the project owner)** â€” all 3 pending SQL migrations are additive/backward-compatible, all referenced helper functions/roles/extensions exist live, and zero destructive DDL exists. **Do not apply until `HOSTED_MIGRATION_EXECUTION_PLAN.md` Â§1 backup prerequisites are verified.**

---

## 1. Current Git State & Local Migrations
- Branch `redesign`, HEAD `c0f460d89c4f324576b0a95be3e12c2d1669a3c7`.
- **41** total `.sql` migration files in `supabase/migrations/`.
- Phases 8 and 9 introduced **zero** new migrations or DB schema changes.

## 2. Actual Hosted Database Schema Findings
- **Engine / Extensions:** PostgreSQL `17.12` (`aarch64-unknown-linux-gnu`), `pgcrypto 1.3`, `postgis 3.3.7`, `uuid-ossp 1.1`, `vector 0.8.2`.
- **Schemas:** `app`, `auth`, `extensions`, `storage`, `supabase_migrations`.
- **Tables:** **85 base tables** in `app` schema; core tables have forced RLS enabled.
- **Roles:** `anon`, `authenticated`, `service_role`, `loksuno_service_worker`, `hackfusion_app`, `postgres` all present.
- **Helper Functions (ALL Verified Present with Safe `SECURITY DEFINER` + `search_path=""`):**
  - `app.admin_is_active()`, `app.admin_is_active(uuid)`
  - `app.is_platform_admin(uuid)`
  - `app.provision_staff_assignment(...)`
  - `app.admin_list_users_and_officers(...)`
  - `app.admin_provision_staff_role(...)`
  - `app.current_actor_id()` (`SECURITY INVOKER`)
- **Governance RLS Already Active & Forced:** `notification_suppressions` (3 policies), `retention_execution_logs` (1 policy), `retention_holds` (1 policy), `staff_provisioning_audit` (1 policy).
- **Important Correction:** `legal_hold_protected` belongs **only** on the new `app.grievance_lifecycle_evidence` table (`20261212000100:102`), **not** on `app.grievance_attachments`. Backend `retention_policies/service.py:76` and `lifecycle_evidence_service.py` target `app.grievance_lifecycle_evidence.legal_hold_protected` correctly.

## 3. Complete Pending Migration Inventory (41 Local vs Live)

| Migration | Live Status | Risk / Data Impact |
|---|---|---|
| `20261208000100_admin_user_type_label.sql` | **ALREADY APPLIED** (verified `'admin'` label & citizen exclusion in `app.admin_list_users_and_officers.prosrc`) | None â€” do **not** modify; idempotent reference only. |
| `20261211000100_grievance_location_provenance.sql` | **PENDING (Confirmed)** | Additive CHECK expansion (`GEOCODED_SEARCH_CONFIRMED`, `MANUAL_MAP_PIN_CONFIRMED`); zero existing rows invalidated. |
| `20261212000100_resolution_and_dispute_evidence.sql` | **PENDING (Confirmed)** | Creates `app.grievance_resolution_attempts`, `app.grievance_lifecycle_evidence`, and nullable `app.grievance_disputes.resolution_attempt_id` (`ON DELETE SET NULL`). Fully backward-compatible with pre-Phase-4R resolved grievances (no fabricated backfill required). |
| `20261213000100_phase5_access_hierarchy_and_governance_fixes.sql` | **PENDING (Confirmed)** | `CREATE OR REPLACE` on `app.admin_provision_staff_role` (`PROMOTE`/`DEMOTE` stale-role cleanup, advisory lock, self-escalation denial, scoped `REVOKE`) + aligns RLS policies on `staff_provisioning_audit`, `retention_holds`, `retention_execution_logs` with `app.is_platform_admin()`. |

*(All earlier migrations through `20261207000200` are represented by the 85 live `app` tables, columns, and triggers verified in Phase 7 & 8/9.)*

## 4. Existing-Data Safety & Destructive-Operation Check
- **Deletes / Drops tables / Drops columns / Type changes:** **NONE** in any of the 3 pending migrations.
- **Historical grievances / disputes / attachments:** Untouched. `grievance_disputes.resolution_attempt_id` is nullable (`DEFAULT NULL`).
- **Immutability & Legal-Hold Guarantees:** `trg_lifecycle_evidence_immutability` protects finalized evidence metadata and prevents retroactively hiding `CASE_PARTICIPANTS` evidence. `legal_hold_protected` defaults `false` and is synced by `retention_policies/service.py`.

## 5. RLS, Security & `SECURITY DEFINER` Review
- `app.admin_provision_staff_role` (`20261213000100`): `SECURITY DEFINER`, `SET search_path = ''`, explicitly checks `app.admin_is_active()` or active `role='admin'` staff assignment, blocks `p_target_user_id = v_actor_id` self-escalation, serializes via `pg_advisory_xact_lock`, revokes `PUBLIC` and `anon`.
- `app.grievance_resolution_attempts` & `app.grievance_lifecycle_evidence` (`20261212000100`): `ENABLE` + `FORCE ROW LEVEL SECURITY`, revokes `PUBLIC`/`anon`, restricts citizens to their own staged/finalized dispute files and `CASE_PARTICIPANTS` resolution evidence, isolates sensitive grievances to assigned officer or admin, and isolates `CITIZEN_OWNER_STAGED` drafts from staff.
- Note: `hackfusion_app` cannot run `has_function_privilege` on `anon`/`authenticated` due to scoped schema privileges (`InsufficientPrivilege`); execute post-migration grant checks using `SUPABASE_MIGRATION_DATABASE_URL`.

## 6. Storage & Video Compatibility
- `storage.objects` currently has `c1_evidence_owner_{select,insert,delete}`. Existing complaint evidence bucket (`EVIDENCE_STORAGE_BUCKET` = `SET`) stays private and untouched.
- **Video Evidence:** `ffmpeg` and `ffprobe` are **NOT_FOUND** on this host. Dedicated private video bucket/policies are not provisioned. `resolution_video_evidence_enabled` remains **`False`**.

## 7. Isolated Migration Test & Local CLI Tools
- **CLI availability on this host:** `psql: NOT_FOUND`, `pg_dump: NOT_FOUND`, `supabase: NOT_FOUND`, `docker: FOUND`, `ffmpeg: NOT_FOUND`, `ffprobe: NOT_FOUND`.
- **Isolated migration dry-run:** **`NOT RUN`** (no local PostgreSQL/staging Supabase branch configured; Docker not started per strategy). Do not treat static SQL inspection as an executed migration test.

## 8. Backup & Recovery Readiness
- **`pg_dump` / `psql` / `supabase` CLI are not installed locally.** Therefore, automated local logical backups cannot run from this shell without installing PostgreSQL client tools or using the Supabase Dashboard.
- **Required before applying migrations:** Confirm Supabase managed daily backup / PITR status in the Supabase Dashboard, and/or install `pg_dump` to take a logical backup with `SUPABASE_MIGRATION_DATABASE_URL`. Note: PostgreSQL backups do **not** include Supabase Storage binary objects (`Greviance_uploads`).

## 9. Environment & Provider Configuration (Names Only â€” Zero Values Exposed)
- **Configured (`SET`):** `API_HOST`, `API_PORT`, `APP_ENV`, `APP_LOG_LEVEL`, `CORS_ORIGINS`, `DATABASE_URL`, `EVIDENCE_*` (5 vars), `GMAIL_OAUTH_*` (3 vars), `LLM_API_KEY`, `LLM_MODEL`, `LLM_PROVIDER`, `LOKSUNO_AI_SPEECH_*` (5 vars), `LOKSUNO_BOOTSTRAP_ADMIN_*` (2 vars), `SPEECH_API_KEY`, `SPEECH_PROVIDER`, `SUPABASE_MIGRATION_DATABASE_URL`, `SUPABASE_PROJECT_REF`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, `SUPABASE_URL`, `VITE_API_BASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`, `VITE_SUPABASE_URL`.
- **Empty (`EMPTY`):** `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` (optional observability).
- **Absent from root `.env` (verify if needed):** `SMTP_*` (required only for live notification outbox delivery; fails closed otherwise) and Gmail mailbox Fernet encryption key (if stored separately or derived).

## 10. Remaining Essential vs Gated Features
See **[REMAINING_FEATURES.md](./REMAINING_FEATURES.md)** for full classification.

## 11. Next Documents
- Execution steps: **[HOSTED_MIGRATION_EXECUTION_PLAN.md](./HOSTED_MIGRATION_EXECUTION_PLAN.md)**
- Post-migration tests: **[LIVE_INTEGRATION_TEST_PLAN.md](./LIVE_INTEGRATION_TEST_PLAN.md)**
- Updated schema baseline: **[SUPABASE_MIGRATION_PLAN.md](./SUPABASE_MIGRATION_PLAN.md)**
- Gate status: **Stopped at hosted migration authorization gate. Zero writes executed.**
