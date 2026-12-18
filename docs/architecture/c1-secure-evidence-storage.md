# LokSuno C1 — Secure Photo & Document Evidence Storage Architecture

**Milestone:** LS-202 (C1)  
**Branch:** `feat/C1-secure-evidence-upload`  
**Status:** Code & unapplied migration/policy artifacts ready; awaiting manual Supabase Dashboard bucket creation (`grievance-evidence`), Storage RLS policy application, and DB-owner migration approval.

---

## 1. End-to-End Trust Boundary & Upload Flow

```text
Citizen Browser (Authenticated Supabase Session JWT)
   │
   ├─► 1. Select files on NewGrievanceScreen or GrievanceDetailScreen
   │      (client pre-check: allowed extensions/MIME, <= 10 MB, max 5 per grievance)
   │
   └─► 2. Multipart POST /api/v1/grievances/{grievance_id}/evidence
          Headers: Authorization: Bearer <citizen_supabase_jwt>
            │
            ▼
FastAPI Backend (Trusted Server Validation Path — NO service-role key)
   ├─► 3. Verify citizen JWT via JWKS / Auth endpoint (`get_current_citizen`)
   ├─► 4. Open PostgreSQL RLS transaction (`open_rls_transaction(citizen.user_id)`)
   │      and verify `app.grievances` ownership + attachment quota (< 5 active)
   ├─► 5. Validate content in `evidence_validation.py`:
   │      - Sanitize display filename; reject path traversal (`..`, `/`, `\`, NUL)
   │      - Enforce 0 < byte_size <= 10 MiB (`EVIDENCE_MAX_FILE_SIZE_MB`)
   │      - Verify extension + declared MIME + actual binary signature:
   │          * JPEG (`FF D8 FF`), PNG (`89 50 4E 47 0D 0A 1A 0A`),
   │            WebP (`RIFF....WEBP`), PDF (`%PDF-1.` / `%PDF-2.`)
   │      - Decode images with Pillow, apply `exif_transpose`, strip all EXIF/GPS/XMP/comments
   │      - Compute final `sha256` checksum and generate `{user_id}/{grievance_id}/{uuid4}.{ext}`
   ├─► 6. Upload sanitized bytes directly to private Supabase Storage REST API:
   │      POST {SUPABASE_URL}/storage/v1/object/{bucket}/{user_id}/{grievance_id}/{uuid}.{ext}
   │      Headers: `apikey: SUPABASE_PUBLISHABLE_KEY`, `Authorization: Bearer <citizen_jwt>`, `x-upsert: false`
   │      (Enforces Storage RLS on `storage.objects`: user folder + grievance ownership)
   └─► 7. Insert metadata row into `app.grievance_attachments` (`scan_status = 'SCAN_UNAVAILABLE'`).
          If Step 7 DB insert fails after Step 6 succeeds, backend immediately invokes
          compensating Storage DELETE with the same citizen JWT to avoid orphaned blobs.
```

---

## 2. Authorized Viewing, Download & Deletion

- **No Public URLs:** `Greviance_uploads` is a **private** bucket (`public = false`). Unauthenticated HTTP access and `getPublicUrl()` are never used.
- **Short-Lived Signed URLs:** `POST /api/v1/grievances/{grievance_id}/evidence/{attachment_id}/signed-url` verifies grievance ownership via `open_rls_transaction(citizen.user_id)` and calls `POST /storage/v1/object/sign/{bucket}/{object_key}` (`expiresIn = 60` seconds) using the citizen's Bearer JWT.
- **Storage RLS Bridge:** Supabase Storage sets `request.jwt.claims` JSON rather than `request.jwt.claim.sub`. Migration `20261129000100_c1_evidence_attachments.sql` provides a minimal, non-spoofable `SECURITY DEFINER` predicate `app.storage_citizen_owns_grievance(text)` reading `auth.uid()` directly so `storage.objects` policies verify grievance ownership without modifying existing `app.grievances` RLS policies. Assigned-officer Storage access is deferred to the Officer Triage milestone.
- **Safe Deletion:** `DELETE /api/v1/grievances/{grievance_id}/evidence/{attachment_id}` verifies ownership, removes the Storage object (`DELETE /storage/v1/object/{bucket}/{object_key}` with the citizen's JWT; tolerates `404`), and soft-deletes the row (`deleted_at = now()`) via the `UPDATE (deleted_at)` grant + RLS policy in migration `20261129000100_c1_evidence_attachments.sql`.

---

## 3. Security Controls & Honest Limitations

- **Mismatched Signatures Rejected:** Spoofed extensions (e.g., an executable or HTML file renamed `.jpg` or `.pdf`) fail magic-byte + Pillow/PDF validation cleanly with HTTP `422`.
- **EXIF Privacy Protection:** Smartphone photos often embed precise GPS coordinates, device serials, and timestamps in EXIF/XMP metadata; `strip_image_metadata_and_validate()` strips all EXIF/GPS tags while preserving visual orientation before bytes ever reach Supabase Storage.
- **Scan Status Honesty:** No external AV scanner is wired in C1; `scan_status` is explicitly persisted as `'SCAN_UNAVAILABLE'` alongside verified MIME and SHA-256 metadata.
