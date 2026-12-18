# I7 — Offline Field-Staff Capture Architecture

**Feature ID:** I7  
**Branch:** `feat/I7-offline-field-staff-capture`  
**Base Branch:** `feat/C7-offline-drafts` (`24dcf8c2f5f348e9933be070c41254b36955a314`)

## 1. Purpose
Enable authorised field staff (`officer`, `supervisor`, `admin`) to capture grievance details while offline, queue them safely in a bounded, encrypted IndexedDB outbox, and synchronise idempotently when connectivity and a valid staff session are present.

## 2. Offline Queue Format & Local Security
- **Database:** IndexedDB (`loksuno_field_capture_v1`, store `field_capture_outbox`, keyPath `idempotencyKey`).
- **Schema Version:** `FIELD_CAPTURE_SCHEMA_VERSION = 1`.
- **Bounded Storage:** `MAX_QUEUE_ITEMS = 50`, `MAX_ESTIMATED_BYTES = 5 MiB`; `QuotaExceededError` and unavailable IndexedDB are surfaced explicitly without silent data loss.
- **Web Crypto Protection:** Payloads are encrypted at rest using standard Web Crypto `AES-GCM` (256-bit key, random 12-byte IV per write) when `crypto.subtle` is available.
  - **Threat Model & Limitations:** AES-GCM protects stored payloads against casual disk/DevTools inspection, but browser-side encryption cannot defend against same-origin XSS or compromised browser extensions. Passwords, refresh tokens, and raw auth credentials are **never** stored.
- **Safe Logout Policy:** Clearing local drafts requires user confirmation when unsynchronised (`LOCAL_DRAFT`, `READY_TO_SYNC`, `SYNC_FAILED`, `CONFLICT`, `AUTH_EXPIRED`) items exist.
- **Service Worker (`public/sw.js`):** Caches only the static application shell and safe public assets. Explicitly bypasses `/api/`, Supabase endpoints, and requests carrying `Authorization` headers.

## 3. Sync Protocol, Idempotency & Conflict Strategy
- **Client Capture:** Assigns a stable UUID `idempotency_key` and `client_captured_at` (ISO-8601 UTC).
- **Backend Endpoint:** `POST /api/v1/field-capture/sync`
  - **Accepted (`201`):** Creates grievance, persists idempotency record with `client_captured_at` and `server_accepted_at = now()`, returns `status: "ACCEPTED"`, `tracking_ref`, and `server_version`.
  - **Duplicate (`200`):** Same `idempotency_key` and actor with matching/non-conflicting version returns `status: "DUPLICATE_IDEMPOTENT"` without creating a duplicate grievance.
  - **Conflict (`409`):** Stale `client_base_version` or differing payload for an existing `idempotency_key` (with `resolution_strategy = "FAIL_ON_CONFLICT"`) returns `status: "CONFLICT"` and `conflict_detail` so the staff member can review and choose `KEEP_SERVER` or `OVERWRITE_WITH_CLIENT`.
  - **Auth Expiry (`401`):** Outbox pauses and marks affected items `AUTH_EXPIRED` until a valid authorised staff session is restored.

## 4. Proposed Unapplied Migration (Idempotency Persistence)
```sql
-- Proposed (UNAPPLIED) migration for server-side field-capture idempotency
CREATE TABLE IF NOT EXISTS app.field_capture_idempotency (
    idempotency_key uuid PRIMARY KEY,
    actor_user_id uuid NOT NULL REFERENCES app.user_profiles(id) ON DELETE CASCADE,
    grievance_id uuid NOT NULL REFERENCES app.grievances(id) ON DELETE CASCADE,
    tracking_ref text NOT NULL,
    payload_sha256 text NOT NULL,
    server_version integer NOT NULL DEFAULT 1,
    client_captured_at timestamptz NOT NULL,
    server_accepted_at timestamptz NOT NULL DEFAULT now()
);
```
Do not apply to hosted Supabase in this task.

## 5. O1/O2 & C1 Dependencies
- **O1/O2 Staff Identity & Assignment:** `StaffAssignmentProvider` reads `app.staff_assignments` (`is_active = true`) and fails closed (`403`) if unavailable.
- **C1 Evidence Upload:** Queued attachment metadata is validated against C1 MIME (`image/jpeg`, `image/png`, `image/webp`, `application/pdf`) and size (`<= 10 MiB`) rules and labelled `LOCAL_QUEUED_NOT_UPLOADED` until C1 signed upload completes post-sync.
