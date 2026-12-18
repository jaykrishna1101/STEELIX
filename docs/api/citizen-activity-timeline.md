# Feature Contract — `LS-206 C10`: Citizen-Visible Grievance Activity Timeline

- **Feature ID:** `LS-206` (`C10`)
- **Owner:** Developer B
- **Branch:** `feat/C10-citizen-activity-timeline`
- **Target:** `integration`
- **Database Impact:** None. Reads existing RLS-scoped `app.grievances`, `app.grievance_status_history`, and `app.audit_events` tables (migrations `0005`, `0007`, `0008`).

---

## 1. Privacy & Security Contract (No Internal Notes)

The citizen activity timeline combines **citizen-safe status transitions** (`app.grievance_status_history`) with an **explicit allowlist** of non-sensitive audit milestones (`app.audit_events`).

### Strict Privacy Rules
1. **Allowlisted audit actions only:** Only `CITIZEN_SUBMITTED`, `GRIEVANCE_SUBMITTED`, `RECEIPT_DOWNLOADED`, `ASSIGNMENT_UPDATED`, `STATUS_UPDATED`, `CLARIFICATION_REQUESTED`, `CITIZEN_CLARIFICATION_ADDED`, `RESOLUTION_RECORDED`, `CASE_REOPENED`, and `CASE_CLOSED` may appear.
2. **Internal notes never exposed:** Any audit action or metadata referencing `internal_note`, `private_note`, `officer_note`, `staff_note`, `internal_comment`, `supervisor_note`, `raw_complaint_text`, `email`, `phone`, `exact_point`, or `token` is dropped.
3. **No staff personal identity exposure:** `actor_user_id` is never returned for officer/supervisor actions; only the coarse `actor_role` (`citizen | officer | supervisor | agent | system`) is returned.
4. **Submission deduplication:** If `GRIEVANCE_SUBMITTED` in `audit_events` accompanies `CITIZEN_SUBMITTED` in `status_history` for the same grievance, the duplicate audit row is suppressed so citizens see one clear submission milestone.

---

## 2. API Contract

### `GET /api/v1/grievances/{ref_or_id}/timeline`
- **Auth:** Bearer Supabase JWT (`get_current_citizen`)
- **Ownership / RLS:** Executed inside `open_rls_transaction(citizen.user_id)`. Returns `404` if the grievance does not exist or belongs to another citizen.
- **Response (`200 OK`, `CitizenActivityTimelineResponse`):**
```json
{
  "grievance_id": "5b9f08a6-7c7d-4e97-9498-3fa6b5d3f120",
  "tracking_ref": "LS-2026-A1B2C3D4",
  "current_status": "SUBMITTED",
  "current_status_label": "Submitted",
  "items": [
    {
      "id": "status:84d1dc03-2c91-4582-b84c-83ec88f274e9",
      "source": "status_history",
      "occurred_at": "2026-11-30T07:15:00+00:00",
      "event_type": "STATUS_TRANSITION",
      "status_code": "SUBMITTED",
      "status_label": "Submitted",
      "actor_role": "citizen",
      "reason_code": "CITIZEN_SUBMITTED",
      "safe_note": "Grievance submitted via LokSuno citizen portal.",
      "safe_details": {}
    }
  ]
}
```

---

## 3. Owned Files

- `docs/api/citizen-activity-timeline.md`
- `backend/app/features/activity_timeline/__init__.py`
- `backend/app/features/activity_timeline/schemas.py`
- `backend/app/features/activity_timeline/service.py`
- `backend/app/features/activity_timeline/router.py`
- `backend/tests/test_activity_timeline_c10.py`
- `frontend/src/features/activity-timeline/*`
- Minimal integration seams: `backend/app/main.py` (1 router registration), `frontend/src/features/citizen-portal/GrievanceDetailScreen.tsx`, `frontend/src/i18n/locales/{en,hi,mr}.json`.
