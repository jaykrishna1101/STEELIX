# O16 — Officer Workload Calendar Architecture

## 1. Overview

O16 provides a calendar-based officer workload management view (`GET /api/v1/officer/workload-calendar` and `OfficerWorkloadCalendar.tsx`) supporting Monthly, Weekly, and Daily views for authorized officers and supervisors.

It is stacked on top of O7, O13, O8, and O15 and reuses:
- `open_rls_transaction`, `_load_active_staff_scope`, and `_build_scope_predicates` from O7 (`officer_queue_service.py`)
- `scoped_officer_key` and `_privacy_officer_label` from O8 (`officer_workload_service.py`)
- Existing `app.grievances` columns (`created_at`, `sla_due_at`, `assigned_officer_id`, `department_id`, `priority`, `status`, `is_sensitive`) and `idx_grievances_queue_scope` / `idx_grievances_sla_due`.

---

## 2. Calendar Event Semantics (Strict Separation)

O16 emits distinct typed events from verified database fields without conflating dates:

| Event Type | Source Column | Rules & Semantics |
|---|---|---|
| `SUBMISSION` | `app.grievances.created_at` | Emitted when `created_at` falls in `[start_date, end_date]` (timezone-normalized). Never labeled as an SLA deadline. |
| `SLA_DUE` | `app.grievances.sla_due_at` | Emitted **only** when `sla_due_at IS NOT NULL` and `sla_due_at` falls in `[start_date, end_date]`. Never approximated from `created_at + sla_days`. |

- **No Fabricated Assignment Dates:** `app.grievances` does not store an `assigned_at` timestamp, and `app.grievance_assignments` is optional/unpopulated prior to O2. Therefore O16 does **not** invent assignment dates.
- **No Duplicate Events:** Each `(grievance_id, event_type)` pair is uniquely keyed (`{grievance_id}:SUBMISSION`, `{grievance_id}:SLA_DUE`), so a grievance appearing on both its submission date and its SLA due date produces two clearly distinguished event types rather than duplicates.
- **Timezone Handling:** Date boundaries (`start_date`, `end_date`) are evaluated in UTC (`Asia/Kolkata` / `UTC` ISO-8601 timestamps) and grouped by calendar date (`YYYY-MM-DD`) in `Asia/Kolkata` (`UTC+05:30`, matching `department_sla_calendars.timezone` default) so Indian municipal officers see consistent local calendar days.

---

## 3. Authorization & Privacy Controls

1. **Staff Scope:** Requires active `officer` or `supervisor` row in `app.staff_assignments`.
2. **Department & Officer Filter Validation:**
   - `department_id` outside `permitted_depts` -> `403 Forbidden`.
   - `officer_key` / `officer_id` resolved only within authorized scope; `assigned_scope = 'assigned_to_me'` and `'unassigned'` enforced in SQL.
   - Non-PII officer abstraction: `scoped_officer_key` + `_privacy_officer_label` (never exposes raw colleague UUIDs or `user_profiles` bypassing RLS).
3. **Sensitive Grievance Isolation:**
   - RLS `grievances_officer_select` and `grievances_supervisor_select` exclude sensitive cases from unauthorized staff.
   - Calendar events never expose citizen names, emails, phone numbers, exact GPS coordinates, or `grievance_private_details`.

---

## 4. O1 / O2 / O5 Integration Assumptions

| Dependency | Integration Point | Current O16 Handling |
|---|---|---|
| **O1 Officer Dashboard** | `/officer/calendar` route & Officer Portal nav bar | Integrated alongside Work Queue, Priority Queue, Workload, and Performance. |
| **O2 Assignment Foundation** | `assigned_officer_id`, `scoped_officer_key`, read-only assignment badge | Exposes typed `assignment_state` (`assigned_to_me`, `assigned_other`, `unassigned`); no reassignment mutation in O16. |
| **O5 SLA Engine** | `app.grievances.sla_due_at` & `sla_calendar_version` | Displays verified `sla_due_at` deadlines when present; explicitly marks cases without `sla_due_at` as `sla_status: "unavailable"` pending O5. |
