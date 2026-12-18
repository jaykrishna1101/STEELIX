# Feature Contract — `LS-204 P1`: Immutable Audit-Event Foundation

- **Feature ID:** `LS-204` (`P1`)
- **Owner:** Developer B
- **Branch:** `feat/P1-audit-history`
- **Target:** `integration`
- **Database Impact:** Uses existing `app.audit_events` (migration `0007`) and `audit_events_scoped_select` RLS (`0008`); proposes additive immutability trigger + `SECURITY DEFINER` append function in `docs/db/proposals/P1_audit_immutability.sql` for the DB Migration Steward (Developer A).

---

## 1. Schema & RLS Audit Review

Existing table (`supabase/migrations/20261127000700_app_ai_workflow_audit_notifications.sql`):
- `app.audit_events(id, grievance_id, actor_user_id, actor_kind, action, target_table, target_id, policy_version, outcome, safe_metadata, occurred_at)`
- `actor_kind` constraint: `'citizen' | 'officer' | 'supervisor' | 'agent' | 'system'`

Existing grants & RLS (`supabase/migrations/20261127000800_indexes_grants_and_rls.sql`):
- `authenticated` holds `GRANT SELECT ON app.audit_events` **only** (zero `INSERT`, `UPDATE`, or `DELETE` grants).
- `audit_events_scoped_select` grants `SELECT` when `grievance_id IS NOT NULL` and the actor has `SELECT` access to that `app.grievances` row.

### Proposed DB Steward Migration (`docs/db/proposals/P1_audit_immutability.sql`)
1. Add `BEFORE UPDATE OR DELETE` trigger (`trg_audit_events_immutable`) calling `app.prevent_audit_mutation()` so `app.audit_events` is strictly append-only at the engine level.
2. Add `SECURITY DEFINER` function `app.append_audit_event(...)` (executable by `authenticated`) that:
   - Requires a non-null `app.current_actor_id()`.
   - Binds `actor_user_id` to `app.current_actor_id()` for human actors (`citizen`, `officer`, `supervisor`) so callers cannot spoof another user's identity.
   - Verifies grievance visibility before appending grievance-scoped audit records.
3. Add `audit_events_self_actor_select` RLS policy so non-grievance actor events (`grievance_id IS NULL`, e.g., `CITIZEN_PROFILE_UPDATED`) are readable by the acting user only.

Until the DB steward applies that migration on the shared database, existing citizen endpoints pass `allow_unprovisioned_fallback=True` when recording events so live citizen flows remain uninterrupted, while `GET /api/v1/grievances/{ref_or_id}/audit` works immediately.

---

## 2. API Contract (Read-Only)

### `GET /api/v1/grievances/{ref_or_id}/audit`
- **Auth:** Bearer Supabase JWT (`get_current_citizen`)
- **Path parameter:** `ref_or_id` (grievance UUID or `tracking_ref`, e.g., `LS-2026-A1B2C3D4`)
- **Ownership / RLS:** Executed inside `open_rls_transaction(citizen.user_id)`. Returns `404` if the grievance does not exist or belongs to another citizen.
- **Response (`200 OK`, `AuditEventListResponse`):**
```json
{
  "grievance_id": "5b9f08a6-7c7d-4e97-9498-3fa6b5d3f120",
  "tracking_ref": "LS-2026-A1B2C3D4",
  "items": [
    {
      "id": "84d1dc03-2c91-4582-b84c-83ec88f274e9",
      "grievance_id": "5b9f08a6-7c7d-4e97-9498-3fa6b5d3f120",
      "actor_user_id": "00000000-0000-4000-8000-000000000101",
      "actor_kind": "citizen",
      "action": "GRIEVANCE_SUBMITTED",
      "target_table": "app.grievances",
      "target_id": "5b9f08a6-7c7d-4e97-9498-3fa6b5d3f120",
      "policy_version": "CATEGORY_MASTER_V1",
      "outcome": "SUCCEEDED",
      "safe_metadata": {
        "tracking_ref": "LS-2026-A1B2C3D4",
        "category_id": "C003",
        "is_sensitive": false
      },
      "occurred_at": "2026-11-30T07:15:00+00:00"
    }
  ]
}
```
- **Errors:**
  - `401 Unauthorized`: Missing, malformed, or expired Bearer JWT.
  - `404 Not Found`: Grievance not found or outside caller's RLS scope.
- **Immutability:** **No** `POST`, `PUT`, `PATCH`, or `DELETE` endpoints exist for `/audit`.

---

## 3. Privacy & Metadata Sanitization

`sanitize_audit_metadata()` strips keys containing sensitive substrings (`password`, `secret`, `token`, `authorization`, `cookie`, `email`, `phone`, `mobile`, `raw_complaint_text`, `description`, `exact_point`, `latitude`, `longitude`, `reporter_display_name`, `reporter_contact_hint`) before storage and on read projection.

---

## 4. Owned Files

- `backend/app/features/audit/__init__.py`
- `backend/app/features/audit/schemas.py`
- `backend/app/features/audit/service.py`
- `backend/app/features/audit/router.py`
- `backend/tests/test_audit_p1.py`
- `docs/api/audit-history.md`
- `docs/db/proposals/P1_audit_immutability.sql`
- Minimal integration seams: `backend/app/main.py` (1 router registration), `backend/app/services/citizen_service.py` & `backend/app/api/v1/citizen.py` (audit event emission hooks).
