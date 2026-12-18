# P2 — Before/After Audit Comparison Architecture

## 1. Existing Audit Schema & P1 Availability

Inspection of `supabase/migrations/20261127000700_app_ai_workflow_audit_notifications.sql` and `20261127000800_indexes_grants_and_rls.sql`:
- `app.audit_events` exists (`id`, `grievance_id`, `actor_user_id`, `actor_kind`, `action`, `target_table`, `target_id`, `policy_version`, `outcome`, `safe_metadata`, `occurred_at`) with RLS policy `audit_events_scoped_select`.
- `app.grievance_status_history` exists (`from_status`, `to_status`, `changed_by_user_id`, `actor_kind`, `reason_code`, `safe_note`, `created_at`).
- **P1 Immutable Audit Foundation Status:** **Unavailable** in this baseline. `app.audit_events` does not yet have a P1 emission pipeline or structured before/after field-change records (`changed_fields`, `previous_values`, `new_values`, `change_reason`, `correlation_id`).
- P2 therefore defines a typed `P1AuditEventProvider` interface (`Protocol`) and ships with:
  - `UnavailableP1AuditProvider` (default in production/runtime when no P1 provider is wired — returns explicit `provider_status: "unavailable"` and **zero fabricated events**).
  - Test adapter implementations injected in unit/integration tests (`backend/tests/test_p2_audit_comparison.py`).

---

## 2. Typed Audit Event Contract (`P1AuditEventRecord`)

| Field | Type | Description |
|---|---|---|
| `event_id` | `str` / `UUID` | Unique immutable audit event identifier |
| `grievance_id` | `UUID` | Target grievance UUID |
| `event_type` | `str` | Canonical event type (e.g., `MODERATION_CORRECTION`, `TRIAGE_OVERRIDE`, `STATUS_TRANSITION`, `ASSIGNMENT_CHANGE`) |
| `actor_key` | `str \| None` | Privacy-safe scoped actor identifier (`scoped_officer_key` or system/agent key; never raw colleague UUID) |
| `actor_type` | `'citizen' \| 'officer' \| 'supervisor' \| 'agent' \| 'system'` | Aligned with `app.audit_events.actor_kind` |
| `occurred_at` | `datetime` | Immutable UTC event timestamp |
| `changed_fields` | `list[str]` | Explicit list of changed field names |
| `previous_values` | `dict[str, str \| None]` | Before values keyed by field name |
| `new_values` | `dict[str, str \| None]` | After values keyed by field name |
| `change_reason` | `str \| None` | Recorded moderation/correction reason |
| `source` | `str` | Event source (`p1_audit_stream`, etc.) |
| `correlation_id` | `str \| None` | Optional correlation identifier |

---

## 3. Field Allowlist & Privacy Filtering (Backend-Enforced)

Only fields in `ALLOWED_AUDIT_DIFF_FIELDS` are ever returned by `GET /api/v1/officer/grievances/{ref_or_id}/audit-comparison`:

| Allowlisted Field | Display Label | Classification |
|---|---|---|
| `category_id` | Category | Public/Operational Reference |
| `subcategory` | Subcategory | Public/Operational Reference |
| `department_id` | Department | Public/Operational Reference |
| `jurisdiction_id` | Jurisdiction | Broad Locality Reference |
| `priority` | Priority | Operational Triage |
| `status` | Canonical Status | Operational Workflow |
| `public_summary` | Public Summary | Public/Non-PII Summary (excluded if `g.is_sensitive = true`) |

**Strictly Excluded (Never Exposed):**
- Passwords, credentials, JWT/auth tokens, internal secrets
- `citizen_user_id`, citizen names, emails, `reporter_display_name`, `reporter_contact_hint`
- `raw_complaint_text`, `exact_point` GPS coordinates, internal-only notes, raw unrestricted JSON snapshots
- Unchanged fields (if `before == after`, omitted from `field_diffs`)
- Sensitive-case `public_summary` diffs when `is_sensitive = true`

All user-controlled strings are HTML-escaped / sanitized on the backend (`html.escape(..., quote=False)` or safe text normalization) and rendered safely via React text nodes (no `dangerouslySetInnerHTML`).

---

## 4. Authorization & Read-Only Guarantees

- **Read-Only:** Zero `POST`/`PUT`/`PATCH`/`DELETE` endpoints; audit history cannot be mutated or deleted.
- **Fail-Closed Access:** Verifies `get_current_citizen`, `open_rls_transaction`, active `officer`/`supervisor` role in `app.staff_assignments`, and verifies that the target grievance (`id` or `tracking_ref`) is visible to the actor under `_build_scope_predicates` (cross-department or unauthorized sensitive grievances return `404` / `403` without leaking existence).
