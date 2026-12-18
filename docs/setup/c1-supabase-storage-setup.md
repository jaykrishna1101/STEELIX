# LokSuno C1 — Manual Supabase Storage & Migration Setup Guide

**Target Owners:** Project / Database Migration Owner  
**Bucket ID:** `Greviance_uploads` (**MUST be created manually in Supabase Dashboard — never via SQL/CLI/API code**)

---

## 1. Manual Bucket Creation (Supabase Dashboard)

1. Open your Supabase Project Dashboard -> **Storage** -> **New bucket**.
2. Configure the exact values below:
   - **Name / Bucket ID:** `Greviance_uploads`
   - **Public bucket:** **OFF** (must remain **Private** — no public object URLs)
   - **Restrict file size:** **ON** -> `10 MB` (`10485760` bytes)
   - **Allowed MIME types:**
     - `image/jpeg`
     - `image/png`
     - `image/webp`
     - `application/pdf`
3. Click **Create bucket**.

---

## 2. Environment Variables Required

Verify these exact non-secret C1 keys exist in your local `.env` and match `.env.example` (existing `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`, `DATABASE_URL`, and `SUPABASE_MIGRATION_DATABASE_URL` are reused with **no service-role secret** required for citizen uploads):

```dotenv
EVIDENCE_STORAGE_BUCKET=Greviance_uploads
EVIDENCE_MAX_FILE_SIZE_MB=10
EVIDENCE_ALLOWED_MIME_TYPES=image/jpeg,image/png,image/webp,application/pdf
EVIDENCE_SIGNED_URL_TTL_SECONDS=60
EVIDENCE_MAX_FILES_PER_GRIEVANCE=5
```

---

## 3. Required Database Migration & Storage RLS Policies (Owner Review & Approval)

### A. Database Schema, Grant & Storage Ownership Helper Migration (Unapplied)
Review and apply FIRST via privileged migration connection (`SUPABASE_MIGRATION_DATABASE_URL`):
- File: [`supabase/migrations/20261129000100_c1_evidence_attachments.sql`](../../supabase/migrations/20261129000100_c1_evidence_attachments.sql)
- Adds:
  - `exif_stripped boolean NOT NULL DEFAULT false` column on `app.grievance_attachments`
  - 10 MiB max size & allowed `verified_mime_type` constraints
  - Active attachment index `idx_grievance_attachments_grievance_active`
  - `GRANT UPDATE (deleted_at) ON app.grievance_attachments TO authenticated`
  - Owner soft-delete RLS policy `grievance_attachments_citizen_soft_delete`
  - Minimal `SECURITY DEFINER` predicate `app.storage_citizen_owns_grievance(p_grievance_id text)` reading `auth.uid()` directly (`REVOKE ALL FROM PUBLIC`, `GRANT EXECUTE TO authenticated`) so Supabase Storage requests (`request.jwt.claims`) validate grievance ownership reliably without altering `app.grievances` RLS (`app.current_actor_id()`).

### B. Storage RLS Policies on `storage.objects` (Unapplied)
After applying Step A, open **Supabase Dashboard -> SQL Editor** as Project Owner and apply:
- File: [`supabase/policies/c1_grievance_evidence_storage_rls.sql`](../../supabase/policies/c1_grievance_evidence_storage_rls.sql)
- Every policy (`c1_evidence_owner_insert`, `c1_evidence_owner_select`, `c1_evidence_owner_delete`) requires **ALL** of:
  1. `bucket_id = 'Greviance_uploads'`
  2. `(storage.foldername(name))[1] = auth.uid()::text` and `array_length(storage.foldername(name), 1) = 2`
  3. Object name matches strict UUID + allowed extension pattern (`^[0-9a-f-]+/[0-9a-f-]+/[0-9a-f-]+\.(jpg|png|webp|pdf)$`)
  4. `app.storage_citizen_owns_grievance((storage.foldername(name))[2])`
- Assigned-officer Storage access is intentionally deferred from C1 and documented for the Officer Triage milestone.

---

## 4. Verification Checklist After Manual Setup

1. Sign in via Magic Link in LokSuno frontend (`npm run dev` + `uvicorn app.main:app`).
2. Create a grievance and upload a valid JPEG/PNG/WebP/PDF under 10 MB -> confirm:
   - Object appears in Dashboard Storage under `Greviance_uploads/<user_id>/<grievance_id>/<uuid>.<ext>` (never original filename).
   - Image EXIF GPS tags from smartphone photo are stripped when downloaded via signed URL.
   - A second authenticated citizen account receives `403`/`404` when attempting upload, signed-URL read, or delete on the first citizen's grievance.
   - Public unauthenticated GET to `/storage/v1/object/public/Greviance_uploads/...` returns `400`/`404` denied.
3. Re-run DB/API checks and mark C1 live verification complete only after all live checks pass.
