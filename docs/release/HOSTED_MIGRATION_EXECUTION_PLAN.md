# LokSuno â€” Hosted Migration Execution Plan (Pending Authorization)

**Authorization Status:** **DO NOT EXECUTE YET.** Requires explicit owner authorization after backup/PITR verification.

**Database Connection Variable:** Use `SUPABASE_MIGRATION_DATABASE_URL` (confirmed `SET` in root `.env`; never print its value). *(Note: `DATABASE_URL` connects as least-privilege `hackfusion_app` and does **not** have DDL or `supabase_migrations` privileges.)*

---

## 1. Pre-Execution Backup & Maintenance Prerequisites
1. **Confirm Supabase Dashboard Backups / PITR:** Record the latest managed backup timestamp before running DDL.
2. **Optional Local Logical Backup:** Install PostgreSQL client tools (`pg_dump`) if an off-Supabase dump is required; save outside the Git repo (never commit backups). Note that Storage binaries require separate object backup if modified.
3. **Maintenance Window:** Stop `python -m app.jobs.workflow_worker` cleanly before running migrations `2` and `3`. Pause write traffic during DDL (`< 5 seconds` expected).

## 2. Exact Ordered Execution Sequence

*(Do **NOT** re-run `20261208000100_admin_user_type_label.sql` â€” verified already applied live.)*

### Step 1 â€” `20261211000100_grievance_location_provenance.sql`
- **Purpose:** Allow `GEOCODED_SEARCH_CONFIRMED` and `MANUAL_MAP_PIN_CONFIRMED` in `app.grievance_locations.location_source` while preserving consent requirements for `BROWSER_GPS_CONFIRMED`.
- **Dependencies:** None beyond existing `app.grievance_locations`.
- **Risk:** Low. Existing rows have valid values (`BROWSER_GPS_CONFIRMED`, `LOCALITY_FALLBACK`, `UNKNOWN`).
- **Pre-check (SQL):** `SELECT location_source, count(*) FROM app.grievance_locations GROUP BY 1;`
- **Post-check (SQL):** `SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = 'app.grievance_locations'::regclass AND conname IN ('grievance_locations_location_source_check', 'chk_confirmed_non_gps_coords');`
- **Recovery:** Re-add original 3-value CHECK constraint only if no rows use the 2 new provenance codes.

### Step 2 â€” `20261212000100_resolution_and_dispute_evidence.sql`
- **Purpose:** Create `app.grievance_resolution_attempts`, `app.grievance_lifecycle_evidence` (with `legal_hold_protected`, immutability trigger, forced RLS), and nullable `app.grievance_disputes.resolution_attempt_id`.
- **Dependencies:** `app.grievances`, `app.user_profiles`, `app.grievance_status_history`, `app.grievance_disputes`, `app.staff_assignments`, `app.current_actor_id()`, role `loksuno_service_worker` (ALL verified live).
- **Risk:** Low-Medium (new tables + nullable FK on `grievance_disputes`).
- **Pre-check (SQL):** Confirm tables do not exist yet; check `app.grievance_disputes` row count.
- **Post-check (SQL):**
  - `SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='app' AND c.relname IN ('grievance_resolution_attempts','grievance_lifecycle_evidence');`
  - Confirm `trg_lifecycle_evidence_immutability` exists on `app.grievance_lifecycle_evidence`.
  - Confirm `resolution_attempt_id` column exists on `app.grievance_disputes`.
- **Recovery:** Run inside a single transaction (`psycopg` / `psql -v ON_ERROR_STOP=1 --single-transaction`); automatic rollback on any error. Post-commit rollback before data writes drops the 2 new tables and `resolution_attempt_id` column; after data writes, restore from PITR/backup.

### Step 3 â€” `20261213000100_phase5_access_hierarchy_and_governance_fixes.sql`
- **Purpose:** Harden `app.admin_provision_staff_role` (`PROMOTE`/`DEMOTE` stale-role cleanup, `pg_advisory_xact_lock`, self-escalation denial, scoped `REVOKE` `P0002`) and align RLS on `staff_provisioning_audit`, `retention_holds`, and `retention_execution_logs` with `app.is_platform_admin()`.
- **Dependencies:** `app.admin_is_active()`, `app.is_platform_admin(uuid)`, `app.current_actor_id()`, `app.provision_staff_assignment(...)`, role `loksuno_service_worker` (ALL verified live).
- **Risk:** Medium (replaces active RPC + 3 RLS policies).
- **Pre-check (SQL):** Verify existing `pg_get_functiondef` of `app.admin_provision_staff_role` and save it locally as rollback SQL.
- **Post-check (SQL):**
  - Verify `prosrc` of `app.admin_provision_staff_role` contains `pg_advisory_xact_lock`, `admin_is_active`, `PROMOTE`, and `DEMOTE`.
  - Verify `has_function_privilege('anon', 'app.admin_provision_staff_role(uuid,uuid,uuid,text,text)', 'EXECUTE')` is `false`.
  - Verify `staff_provisioning_admin`, `retention_holds_staff`, and `retention_execution_logs_staff` policies include `is_platform_admin`.
- **Recovery:** Re-apply the saved pre-migration `app.admin_provision_staff_role` and prior policy definitions.

## 3. Execution Method (Validated Against This Host)
Since `psql` and `supabase` CLI are **not** installed locally, execute via Python `psycopg` inside `backend\.venv\Scripts\python.exe` (already installed and verified connected) OR via the Supabase Dashboard SQL Editor in the exact order above:
- Each migration runs inside an explicit single transaction with rollback on error.
- Record applied versions in `supabase_migrations.schema_migrations` only **after** each transaction commits cleanly and post-checks pass.
- Do **not** run any migration-history repair command.

## 4. Service Startup & Verification After Migration
1. Restart backend API:
   `Set-Location backend; .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000`
2. Restart workflow worker:
   `Set-Location backend; .\.venv\Scripts\python.exe -m app.jobs.workflow_worker`
3. Frontend:
   `Set-Location frontend; pnpm build; pnpm preview --host 127.0.0.1 --port 4173`
4. Run **[LIVE_INTEGRATION_TEST_PLAN.md](./LIVE_INTEGRATION_TEST_PLAN.md)**.
