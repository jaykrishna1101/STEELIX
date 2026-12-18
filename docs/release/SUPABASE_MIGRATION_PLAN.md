# LokSuno â€” Hosted Supabase Migration Plan (Phase 7 Read-Only Audit)

- **Audit date:** 2026-12-12
- **Connection mode:** Strictly read-only (`default_transaction_read_only=on`) via existing `.env` `DATABASE_URL` (no credentials logged or modified)
- **Hosted DB engine:** PostgreSQL `17.12` (`aarch64-unknown-linux-gnu`), database `postgres`, connected role `hackfusion_app`
- **Active mutations executed:** **NONE** (Zero migrations applied to hosted Supabase per Phase 7 authorization gate)

---

## 1. Live Hosted Schema Snapshot vs Repository

Read-only `pg_catalog` inspection confirmed **85 base tables** in the `app` schema, with RLS enabled and forced on core grievance, location, attachment, staff, and platform-admin tables:

| Table | RLS Enabled | RLS Forced | Policy Count | Live Compatibility Notes |
|---|---|---|---|---|
| `app.grievances` | `true` | `true` | 8 | Already has `incident_date`, `incident_duration`, `desired_outcome`, `is_sensitive`, `version`; triggers `trg_enforce_grievance_category_policy`, `trg_grievances_bump_version`. |
| `app.grievance_locations` | `true` | `true` | 3 | Has `exact_point`, `location_source`, `accuracy_metres`, `consent_granted_at`, `captured_at`, `confirmed_by_citizen_at`. **Delta:** `grievance_locations_location_source_check` only permits `BROWSER_GPS_CONFIRMED`, `LOCALITY_FALLBACK`, `UNKNOWN`. |
| `app.grievance_attachments` | `true` | `true` | 4 | Has `storage_bucket`, `storage_object_key`, `verified_mime_type`, `file_size_bytes`, `sha256`, `scan_status`, `visibility`, `deleted_at`, `exif_stripped`. *(Note: `legal_hold_protected` belongs on the new `app.grievance_lifecycle_evidence` table, not `grievance_attachments`.)* |
| `app.grievance_disputes` | `true` | `true` | â€” | Triggers `trg_c9_dispute_immutable`, `trg_validate_c9_dispute_submission` active. |
| `app.user_profiles` | `true` | â€” | â€” | Already has `contact_phone`, `home_jurisdiction_id`, `home_locality`, `home_postal_code`, `preferred_language`. |
| `app.staff_assignments` | `true` | `true` | 2 | Has `user_id`, `department_id`, `jurisdiction_id`, `role`, `is_active`, `created_by`. |
| `app.platform_admins` | `true` | `true` | 2 | Present and RLS-enforced. |
| `app.retention_holds` | â€” | â€” | â€” | Present (`grievance_id`, `attachment_id`, `hold_reason`, `placed_by_user_id`, `is_active`, `released_at`). |
| `app.notification_suppressions` | â€” | â€” | â€” | Present. |
| `app.grievance_intake_idempotency` | â€” | â€” | â€” | Present. |
| `app.grievance_resolution_attempts` | **MISSING** | â€” | â€” | Introduced by pending migration `20261212000100`. |
| `app.grievance_lifecycle_evidence` | **MISSING** | â€” | â€” | Introduced by pending migration `20261212000100`. |

### Live Storage Policies (`storage.objects`)
- `c1_evidence_owner_select` (`SELECT`, `PERMISSIVE`)
- `c1_evidence_owner_insert` (`INSERT`, `PERMISSIVE`)
- `c1_evidence_owner_delete` (`DELETE`, `PERMISSIVE`)
- *Note:* Dedicated private resolution-video bucket/policies are **not provisioned**, and `ffmpeg`/`ffprobe` are **not available** on this host; `resolution_video_evidence_enabled` remains `False`.

### Live Database Function Deltas
| Function | `checks_platform_admins` | `has_promote_logic` | `has_advisory_lock` | Required Action |
|---|---|---|---|---|
| `app.admin_list_users_and_officers` | `true` | `false` | `false` | **Already applied on live DB** (`'admin'` label + citizen exclusion verified in `prosrc` during Phase 8/9). |
| `app.admin_provision_staff_role` | `false` | `false` | `false` | **Outdated on live DB** â€” requires `20261213000100` for atomic `PROMOTE`/`DEMOTE`, advisory lock, and admin authority checks. |

*(Note: `supabase_migrations.schema_migrations` exists in catalog, but `hackfusion_app` lacks `SELECT` privilege on it; run migration history inspection with the Supabase migration/owner role during release.)*

---

## 2. Pending Migrations (Exact Execution Order)

Apply **strictly in filename timestamp order** during an authorized release window using a privileged migration role (not `hackfusion_app`):

| Order | Migration File | Verified Live Status | Key Schema / Function Changes |
|---|---|---|---|
| **1** | `20261208000100_admin_user_type_label.sql` | **ALREADY APPLIED (Verified Live)** | `app.admin_list_users_and_officers` already contains `'admin'` label logic and excludes platform admins from `p_user_type = 'citizen'`. Keep as idempotent reference only. |
| **2** | `20261211000100_grievance_location_provenance.sql` | **PENDING (Confirmed)** | Expands `grievance_locations_location_source_check` to permit confirmed searched and manually placed map pin provenance alongside `BROWSER_GPS_CONFIRMED`, `LOCALITY_FALLBACK`, and `UNKNOWN`. |
| **3** | `20261212000100_resolution_and_dispute_evidence.sql` | **PENDING (Confirmed)** | Creates `app.grievance_resolution_attempts` and `app.grievance_lifecycle_evidence` with RLS, immutable attempt linkage, and dispute counter-evidence support. |
| **4** | `20261213000100_phase5_access_hierarchy_and_governance_fixes.sql` | **PENDING (Confirmed)** | Hardens `app.admin_provision_staff_role` (`PROMOTE`/`DEMOTE` consistency, advisory lock, self-escalation denial, scoped `REVOKE` `P0002`) and aligns RLS policies on `staff_provisioning_audit`, `retention_holds`, and `retention_execution_logs` with `app.is_platform_admin()`. |

*(Isolated local Postgres/Docker database verification of these 4 SQL scripts: **`NOT RUN`** â€” no isolated PostgreSQL instance is provisioned on this host.)*

---

## 3. Prerequisites, Backup & Execution Procedure

1. **Backup / PITR Verification:** Confirm Supabase Point-in-Time Recovery (PITR) is active and take a logical schema + data dump (`pg_dump --format=custom`) before applying any migration.
2. **Freeze Traffic / Maintenance Window:** Briefly pause `workflow_worker` and write endpoints while applying migrations `3` and `4` (DDL + function replacement).
3. **Run in Order via Supabase CLI or Migration Owner Role:**
   ```bash
   # Execute using privileged DB role in staging first, then production:
   psql "$MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -f supabase/migrations/20261208000100_admin_user_type_label.sql
   psql "$MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -f supabase/migrations/20261211000100_grievance_location_provenance.sql
   psql "$MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -f supabase/migrations/20261212000100_resolution_and_dispute_evidence.sql
   psql "$MIGRATION_DATABASE_URL" -v ON_ERROR_STOP=1 -f supabase/migrations/20261213000100_phase5_access_hierarchy_and_governance_fixes.sql
   ```
4. **Post-Migration Verification Queries (Run as Read-Only):**
   - Confirm `app.grievance_resolution_attempts` and `app.grievance_lifecycle_evidence` exist with `relrowsecurity = true` and `relforcerowsecurity = true`.
   - Confirm `grievance_locations_location_source_check` contains the new provenance values.
   - Confirm `grievance_attachments.legal_hold_protected` column exists.
   - Confirm `pg_proc.prosrc` for `app.admin_provision_staff_role` contains `pg_advisory_xact_lock`, `platform_admins`, and `PROMOTE`.
   - Run the previously skipped hosted RLS suite (`pytest -m hosted_rls` or the 15 skipped tests) against staging before enabling production traffic.
5. **Rollback / Recovery Plan:**
   - Migrations `1`, `2`, and `4` are primarily `CREATE OR REPLACE FUNCTION`, constraint expansion, and additive columns; restore prior function definitions or drop added columns only if no rows rely on them.
   - If migration `3` fails mid-flight inside a single transaction (`ON_ERROR_STOP=1`), PostgreSQL rolls back cleanly. If post-deploy rollback is required after data writes, restore from the pre-migration `pg_dump` / Supabase PITR snapshot to preserve immutable audit and resolution attempt history.

---

## 4. Operational Startup Commands (Non-Docker)

From `Project/hackfusion-grievance-platform`:

- **Backend API:**
  ```powershell
  Set-Location backend
  .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
  ```
- **Background Workflow Worker:**
  ```powershell
  Set-Location backend
  .\.venv\Scripts\python.exe -m app.jobs.workflow_worker
  ```
- **Frontend Dev / Preview:**
  ```powershell
  Set-Location frontend
  pnpm dev        # local dev server
  pnpm build; pnpm preview --host 127.0.0.1 --port 4173   # built bundle
  ```
