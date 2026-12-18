# Feature Contract — `LS-205 P3`: Explicit Consent Records & Revocation

- **Feature ID:** `LS-205` (`P3`)
- **Owner:** Developer B
- **Branch:** `feat/P3-consent-records`
- **Target:** `integration`
- **Database Impact:** Proposes `app.consent_records` table + RLS in `docs/db/proposals/P3_consent_records.sql` for the DB Migration Steward (Developer A).

---

## 1. Consent Model & Explicit Attributes

Every consent decision explicitly records:
- **Actor:** `actor_user_id` (server-verified from Supabase JWT, never client-supplied)
- **Purpose:** `GRIEVANCE_SUBMISSION_ROUTING | DEVICE_GPS_LOCATION | EVIDENCE_ATTACHMENT_PROCESSING | NOTIFICATION_UPDATES`
- **Version:** explicit policy version string (e.g. `"v1"`) validated against the server catalog
- **Status:** `'GRANTED' | 'REVOKED'`
- **Timestamps:** `granted_at` (set on grant) and `revoked_at` (set on revocation, preserving `granted_at`)

---

## 2. API Endpoints

### `GET /api/v1/me/consents`
- **Auth:** Bearer Supabase JWT (`get_current_citizen`)
- **Response (`200 OK`, `ConsentListResponse`):**
  - `purposes`: authoritative server-defined consent purpose catalog with current versions.
  - `records`: citizen's persisted consent records ordered newest first.
  - `persistence_mode`: `"database"` when `app.consent_records` is provisioned, or `"migration_pending"` if the steward migration has not yet been applied.

### `POST /api/v1/me/consents`
- **Auth:** Bearer Supabase JWT
- **Request (`GrantConsentRequest`, `extra="forbid"`):**
```json
{
  "purpose": "DEVICE_GPS_LOCATION",
  "consent_version": "v1",
  "grievance_id": null,
  "context_note": "Opted in from citizen profile settings"
}
```
- **Validation & Security:**
  - Rejects unknown `purpose` or mismatched `consent_version` (`422`).
  - If `grievance_id` is supplied, verifies ownership under `open_rls_transaction(citizen.user_id)` (`404` if not owned).
  - Returns `201 Created` (`ConsentRecordResponse`). Returns `503` if `app.consent_records` is not yet provisioned.

### `POST /api/v1/me/consents/{consent_id}/revoke`
- **Auth:** Bearer Supabase JWT
- **Request (`RevokeConsentRequest`, `extra="forbid"`):** `{ "reason": "Optional note" }`
- **Behaviour:**
  - Transitions an owned `GRANTED` record to `REVOKED` with `revoked_at = now()`, preserving `granted_at` for auditability.
  - Returns `404` if record does not exist or belongs to another citizen; `409` if already revoked.

---

## 3. Owned Files

- `docs/api/consent-records.md`
- `docs/db/proposals/P3_consent_records.sql`
- `backend/app/features/consent/__init__.py`
- `backend/app/features/consent/schemas.py`
- `backend/app/features/consent/service.py`
- `backend/app/features/consent/router.py`
- `backend/tests/test_consent_p3.py`
- `frontend/src/features/consent/*`
- Minimal integration seams: `backend/app/main.py` (1 router registration), `frontend/src/features/citizen-portal/ProfileScreen.tsx` (renders `ConsentPreferencesPanel`), `frontend/src/i18n/locales/{en,hi,mr}.json`.
