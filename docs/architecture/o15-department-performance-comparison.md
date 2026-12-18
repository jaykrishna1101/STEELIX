# O15 — Department Performance Comparison Architecture

## 1. Overview

O15 provides an explainable, permission-controlled department performance analytics API (`GET /api/v1/officer/analytics/department-performance`) and dashboard (`DepartmentPerformanceDashboard.tsx`) for LokSuno.

It is built as a stacked feature on top of O7 (Department Work Queue), O13 (Priority Work Queue), and O8 (Officer Workload Distribution), reusing their PostgreSQL RLS transaction boundary (`open_rls_transaction`) and staff-assignment authorization helpers (`_load_active_staff_scope`, `_build_scope_predicates`).

---

## 2. Authorization & Privacy Model

1. **Staff Authentication:** Requires valid Supabase JWT (`get_current_citizen`) and at least one active row in `app.staff_assignments` with `role IN ('officer', 'supervisor')`.
2. **Department Scope Enforcement:**
   - All requested `department_ids` are validated against the actor's active `staff_assignments`.
   - Any request containing an unauthorized `department_id` fails closed with `403 Forbidden`.
3. **Cross-Department Comparison:**
   - Permitted **only** when the actor holds an active `supervisor` role in `app.staff_assignments` across multiple authorized departments.
   - Ordinary `officer` actors are restricted to their own authorized department scope (`can_compare_departments = false`) and cannot view unrelated department aggregates.
4. **No PII Exposure:**
   - The endpoint never returns citizen names, emails, phone numbers, exact GPS coordinates, individual grievance IDs, or tracking references.
   - Sensitive grievances (`is_sensitive = true`) remain protected by RLS (`grievances_supervisor_select` excludes sensitive grievances; `grievances_officer_select` limits sensitive grievances to the explicitly assigned officer).
5. **Small-Count Suppression (`k = 5`):**
   - Subgroup breakdown cells (category distribution, jurisdiction backlog breakdown) with `1 <= count < 5` have their count masked (`count = null, suppressed = true`) to prevent statistical re-identification.

---

## 3. SQL Aggregation & Schema Reuse

- **Zero New Tables Required:** Uses existing `app.grievances`, `app.departments`, `app.category_master`, `app.jurisdictions`, `app.grievance_status_history`, and `app.historical_grievances`.
- **Existing Indexes:** Leverages `idx_grievances_queue_scope (department_id, jurisdiction_id, status, priority)` and `idx_staff_assignments_user_active (user_id, department_id, jurisdiction_id)`.
- **Single-Pass SQL Aggregation:** Uses `COUNT(*) FILTER (...)`, `AVG(...)`, and `PERCENTILE_CONT(...) WITHIN GROUP (...)` in PostgreSQL rather than loading grievance rows into Python memory.

---

## 4. Data Provenance Separation

- **Live Operational (`LIVE_OPERATIONAL`):** Aggregated from `app.grievances` under RLS.
- **Synthetic Historical (`SYNTHETIC_DEMO`):** Aggregated separately from `app.historical_grievances` (scoped to the actor's authorized `department_ids`) and returned in a dedicated `synthetic_historical` section. Never merged into live totals.
- **Unavailable (`UNAVAILABLE`):** O5 SLA metrics (`sla_compliance_rate_pct`, `sla_breach_count`) are explicitly marked unavailable with structured reason codes.

---

## 5. Pending Integration Dependencies

| Dependency | Owner | Current O15 Handling |
|---|---|---|
| **O1/O2 Officer Auth & Staff Provisioning** | Developer B | Uses existing `app.staff_assignments` + RLS; awaiting real staff accounts for live verification. |
| **O3 Canonical Status Transitions** | Developer B | Reads canonical `status`, `resolved_at`, `closed_at`, and `grievance_status_history` directly. |
| **O5 Working-Day SLA Engine** | Developer B | Typed `SlaPerformanceMetric` interface prepared; all working-day SLA metrics marked `UNAVAILABLE` until O5 integrates `department_sla_calendars` and `holiday_calendars`. |
