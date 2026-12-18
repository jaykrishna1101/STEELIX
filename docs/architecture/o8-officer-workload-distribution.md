# O8 Architecture — Officer Workload Distribution

**Feature ID:** O8 — Officer Workload Distribution View and Workload Summaries  
**Branch:** `feat/O8-officer-workload-distribution` (stacked on O13 `4a7f722` -> O7 `69661c1`)  
**Owner:** Developer A  
**Status:** Backend SQL aggregation API (`GET /api/v1/officer/workload`), deterministic workload/SLA metrics, and `OfficerWorkloadDashboard.tsx` complete; real colleague display names await Developer B's O2 staff directory, and live staff analytics await provisioned accounts in `app.staff_assignments`.

---

## 1. Existing Data Model & Privacy-Safe Officer Abstraction

Reuses verified schema (`20261127000400`–`000800`):
- `app.staff_assignments` (`user_id`, `role`, `department_id`, `jurisdiction_id`, `is_active`).
- `app.grievances` (`assigned_officer_id`, `status`, `priority`, `sla_due_at`, `department_id`, `jurisdiction_id`, `is_sensitive`, `created_at`).
- Existing queue indexes (`idx_grievances_queue_scope`, `idx_grievances_assigned_officer`, `idx_grievances_sla_due`, `idx_staff_assignments_user_active`). **No new SQL migration is required.**

### Respecting `user_profiles` and `staff_assignments` RLS
- Existing RLS policies `user_profiles_self_select` and `staff_assignments_self_select` prevent querying arbitrary colleague rows directly.
- O8 aggregates `app.grievances` strictly through `open_rls_transaction` (`grievances_officer_select` and `grievances_supervisor_select`).
- Instead of fabricating officer names or exposing raw UUIDs in DTOs, O8 derives a deterministic non-PII scoped token (`officer_key = "off-" + sha256(uuid)[:10]`) with privacy-safe labels (`"You (Assigned Officer)"` for `actor.user_id`, or `"Department Officer <HEX>"`) and `directory_available = false`.

---

## 2. Deterministic Metric Definitions

All aggregates use identical RLS scope + applied query filters (`total == assigned + unassigned == active + resolved`):

1. **Assigned Workload (`assigned_grievances`):** Count of authorized grievances with `assigned_officer_id IS NOT NULL`.
2. **Active Workload (`active_grievances` / `active_assigned`):** Authorized grievances in non-terminal canonical statuses (`status NOT IN ('RESOLVED', 'CLOSED')`).
3. **Unassigned Workload (`unassigned_grievances`):** Authorized grievances with `assigned_officer_id IS NULL` (reassignment intentionally omitted in O8).
4. **Priority Workload:** Counts grouped by canonical `app.grievances.priority` (`CRITICAL`, `HIGH`, `MEDIUM`, `LOW`, or `unspecified` if missing).
5. **Overdue Workload:** Active grievances (`status NOT IN ('RESOLVED', 'CLOSED')`) with a non-null `sla_due_at < now()`. Cases missing `sla_due_at` are counted separately under `missing_sla_grievances`.
6. **Distribution Share (`share_of_total_percent`):** `(assigned_total / total_grievances) * 100` rounded to 1 decimal place (`0.0` when `total_grievances == 0`).

Workload counts intentionally exclude AI scoring, equality assumptions, or officer performance rankings (performance metrics belong to future O15).

---

## 3. API Contract (`GET /api/v1/officer/workload`)

### Validated Query Parameters
- `department_id`: `uuid | null` (`403` if outside actor's active `staff_assignments`)
- `officer_id`: `uuid | null`
- `officer_key`: `string | null` (scoped non-PII token)
- `priority`: `'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW' | null`
- `status`: `CanonicalStatus | null`
- `jurisdiction_id`: `uuid | null`
- `sla_state`: `'all' | 'overdue' | 'on_track' | 'no_sla'`
- `date_from`, `date_to`: `YYYY-MM-DD | null` (`400` if `date_from > date_to`)
- `sort`: `'highest_workload' | 'lowest_workload' | 'most_critical' | 'most_overdue' | 'officer_label'`

### Response (`OfficerWorkloadResponse`)
Returns `actor_user_id`, `staff_roles`, `permitted_departments`, `department_summary`, `officer_workloads`, `unassigned_workload`, `priority_breakdown`, `status_breakdown`, `sla_breakdown`, `applied_filters`, `filter_options`, `officer_filter_options`, `metric_definitions`, and `data_availability`.

---

## 4. Security & RLS Guarantees
- Reuses `officer_queue_service`'s `_load_active_staff_scope` and `_build_scope_predicates` inside `open_rls_transaction`.
- Rejects unauthenticated callers (`401`), ordinary citizens/inactive staff (`403`), and cross-department `department_id` queries (`403`).
- Respects `is_sensitive` isolation and never touches `app.grievance_private_details` or citizen PII.
