# LokSuno C1 — Reference Repository Reuse Matrix

**Milestone:** LS-202 (C1) — Secure Photo & Document Evidence Upload  
**Branch:** `feat/C1-secure-evidence-upload`  
**Permission Basis:** Written permission confirmed by the relevant repository owners within the HackFusion project scope. Applicable licence notices and attribution notes are preserved below.

---

## 1. Reused Reference Implementations

| Original Repository | Licence & Notice | Exact Source File | Original Function / Component | Adapted Destination File | What Was Reused | What Was Rewritten | New Dependencies |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **FixMyStreet** (`mysociety/fixmystreet`) | GNU Affero GPL v3 (`LICENSE.txt`, Copyright (c) UK Citizens Online Democracy; reused with confirmed written owner permission) | `fixmystreet/perllib/FixMyStreet/PhotoStorage.pm` | `detect_type` (`0xff 0xd8` JPEG, `0x89 0x50` PNG, `RIFF....WEBP` magic-byte header checks), `get_fileid` (content hash ID), `validate_key` (strict pattern guard on storage keys) | `backend/app/services/evidence_validation.py` (`detect_mime_by_signature`, `compute_sha256`, `build_storage_object_key`) | Magic-byte binary inspection instead of trusting MIME headers alone, content SHA-256 checksum calculation, and opaque UUID/hash object key generation | Rewrote Perl regexes into typed Python validators adding `%PDF-` signature checks, Pillow container verification, and `{user_id}/{grievance_id}/{uuid}.{ext}` object paths | Existing `pillow` (`>=12.0.0`), stdlib `hashlib`, `uuid` |
| **FixMyStreet** (`mysociety/fixmystreet`) | GNU Affero GPL v3 (`LICENSE.txt`, Copyright (c) UK Citizens Online Democracy; reused with confirmed written owner permission) | `fixmystreet/perllib/FixMyStreet/ImageMagick.pm`, `fixmystreet/perllib/Open311.pm` | `auto_orient`, `strip` (`AutoOrient()` then `Strip()` to preserve orientation while removing EXIF/GPS tags before saving blob) | `backend/app/services/evidence_validation.py` (`strip_image_metadata_and_validate`) | Auto-orient pixels (`ImageOps.exif_transpose`) followed by metadata stripping (`EXIF`, GPS IFD, XMP, text comments) prior to storage | Rewritten from `Image::Magick` Perl wrapper to Python `Pillow` (`PIL.Image` + `PIL.ImageOps`) preserving JPEG/PNG/WebP pixels cleanly with zero ImageMagick CLI dependency | `pillow` |
| **FixMyStreet** (`mysociety/fixmystreet`) | GNU Affero GPL v3 (`LICENSE.txt`, Copyright (c) UK Citizens Online Democracy; reused with confirmed written owner permission) | `fixmystreet/perllib/FixMyStreet/App/Controller/Photo.pm` | `index` (owner/authorized-body access check before emitting non-public report photo; 404/deny otherwise) | `backend/app/services/evidence_service.py` (`create_signed_evidence_url`, `list_grievance_evidence`, `delete_grievance_evidence`) | Explicit ownership verification (`g.citizen_user_id == citizen.user_id`) prior to reading or removing case evidence | Adapted from Catalyst DBIC lookup + direct binary output to FastAPI + PostgreSQL RLS + short-lived Supabase Storage signed URLs (`expiresIn=60`) | `httpx` |
| **Sahana Eden** (`sahana/eden`) | MIT (`LICENSE`, Copyright (c) 2009–2026 Sahana Software Foundation) | `eden/modules/s3db/doc.py` | `DocumentModel` (`doc_document` table metadata: original file ref, `mime_type`, `checksum`, permitted extension guard `IS_FILE`, soft/cleanup lifecycle) | `supabase/migrations/20261129000100_c1_evidence_attachments.sql`, `backend/app/schemas/citizen.py` (`GrievanceAttachmentItem`) | Separating uploaded file binaries from relational attachment metadata rows (`verified_mime_type`, `sha256`, `file_size_bytes`, `original_filename`) | Mapped web2py DAL table definition onto LokSuno's PostgreSQL `app.grievance_attachments` schema with strict `FORCE ROW LEVEL SECURITY` and private Storage object linkage | Existing PostgreSQL / `psycopg` |
| **Agent-Flow** (`agent-flow`) | MIT / HackFusion reference permission | `agent-flow/app/src/static.ts` | `MIME_TYPES` strict allowlist + path-traversal containment guard | `backend/app/services/evidence_validation.py` (`sanitize_display_filename`) | Rejecting directory traversal (`..`, `/`, `\`), control bytes, and unapproved MIME/extension pairings via closed allowlists | Adapted static-file extension guard into display-filename sanitizer paired with UUID storage keys (never placing original filenames in Storage paths) | None |

---

## 2. Other Audited Reference Repositories

- **`Claude-Office`**: Inspected across `.ts` / `.py` modules (`hooks/agent-tracker.py`, `tests/*.test.ts`); contains Claude transcript attachment schemas and release script asset references only, with no citizen evidence upload or image sanitization implementation applicable to C1.

---

## 3. Security & Architecture Scope Notes

- **Zero Service-Role Uploads:** All citizen upload, signed-URL generation, and delete calls to Supabase Storage REST endpoints authenticate strictly with the citizen's verified Bearer JWT + `SUPABASE_PUBLISHABLE_KEY`, enforcing Supabase Storage RLS policies alongside backend ownership checks.
- **Honest Scan Status:** No antivirus daemon is installed in this milestone; uploaded evidence metadata explicitly records `scan_status = 'SCAN_UNAVAILABLE'` after binary signature & EXIF sanitization checks and never falsely claims malware scanning.
