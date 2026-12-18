# LokSuno â€” Hosted Production Release Checklist

**Status:** **NOT YET EXECUTED** â€” Do **not** declare production-ready until every mandatory gate below is checked off by an authorized release owner.

---

## 1. Pre-Migration Backups & Access
- [ ] Confirm Supabase Point-in-Time Recovery (PITR) is active on the target project.
- [ ] Take a logical backup (`pg_dump --format=custom`) using the migration owner role before touching schema.
- [ ] Pause `workflow_worker` and write traffic during migration execution.

## 2. Apply Pending Hosted SQL Migrations (Exact Order)
*(Note: `20261208000100_admin_user_type_label.sql` was verified already applied on live PostgreSQL `17.12` via `admin_list_users_and_officers`.)*
- [ ] Apply `supabase/migrations/20261211000100_grievance_location_provenance.sql` (`location_source` CHECK constraint expansion).
- [ ] Apply `supabase/migrations/20261212000100_resolution_and_dispute_evidence.sql` (`grievance_resolution_attempts`, `grievance_lifecycle_evidence`, RLS, immutable triggers).
- [ ] Apply `supabase/migrations/20261213000100_phase5_access_hierarchy_and_governance_fixes.sql` (`admin_provision_staff_role` hardening, advisory lock, `legal_hold_protected` propagation, overlapping hold isolation).
- [ ] Run post-migration verification queries from `SUPABASE_MIGRATION_PLAN.md` Â§3.

## 3. Live Hosted Security, RLS & Integration Verification
- [ ] Run the **15 skipped hosted Supabase RLS/storage tests** in staging/post-migration environment and confirm `0` failures.
- [ ] Verify real Supabase Auth round-trips: email/password signup + confirmation, password recovery, officer invite activation (`type=invite`), and Google OAuth PKCE callback returning to `/portal/report?category=<slug>`.
- [ ] Verify cross-citizen, cross-department, cross-jurisdiction, sensitive-case, and revoked-officer `403` denials against live hosted endpoints.
- [ ] Verify Gmail OAuth2 connect/sync/revoke (if enabled) with approved department mailbox credentials; confirm AI cannot send outbound email.

## 4. Provider & Runtime Configuration
- [ ] Verify `.env` / secret-manager values for Supabase URL, anon key, DB URL, Gemini/AI provider keys, Fernet mailbox encryption key, and SMTP credentials (never commit secrets).
- [ ] Start backend API (`uvicorn app.main:app --host 0.0.0.0 --port 8000`) behind TLS reverse proxy.
- [ ] Start background worker (`python -m app.jobs.workflow_worker`) and confirm job lease/drain behavior on a synthetic test grievance.
- [ ] Deploy compiled frontend `dist/` (`pnpm build`) with SPA fallback routing to `index.html`.

## 5. Optional / Future Gated Capabilities (Keep OFF Until Verified)
- [ ] **Resolution Video (`resolution_video_evidence_enabled=False`):** Do NOT enable until `ffmpeg`/`ffprobe` are installed, `25 MB`/`60s` limits are load-tested, and dedicated private video storage policies are reviewed.
- [ ] **Public Disclosure (`p6_public_record_disclosure_enabled=False`, `public_rate_limiter_backend="unavailable"`):** Do NOT enable until backed by Redis/Postgres rate limiter and privacy-reviewed anonymous projection views.
- [ ] **Report Exports (`p6_export_policy_enabled=False`):** Keep gated until formal export policy approval.
- [ ] **Anonymisation (`p4_anonymisation_enabled=False`) & CNN Evaluation (`enable_cnn_image_similarity=False`):** Keep gated until authorized.
- [ ] **Worker Heartbeat Telemetry:** Optional enhancement to replace honest `Unknown (no heartbeat telemetry)` in `/admin/operations`.

## 6. Post-Release Smoke Checks
- [ ] Confirm `/`, `/services`, `/track`, `/login`, `/admin/login`, `/help` load over HTTPS with `0` console errors.
- [ ] Submit one synthetic test grievance end-to-end (draft -> submit -> intake -> worker classify -> officer review -> resolution -> feedback) and clean up synthetic test data cleanly.
- [ ] Push `redesign` branch / open PR for merge to `main` only after explicit owner approval.
