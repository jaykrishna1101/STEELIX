# O15 — Department Performance Comparison: Formal Metric Dictionary

**Feature:** O15 — Department Performance Comparison  
**Status:** Specification & Implementation Baseline (Pending O5 SLA Engine & Live Staff-Account Verification)  
**Department Attribution Rule:** All metrics in O15 use **current department assignment** (`app.grievances.department_id`) consistently across summary cards, department comparison tables, charts, and drill-in links. Attribution is never mixed between creation-time department, resolution-time department, and current department within any view.

---

## 1. Global Population & Provenance Rules

| Rule | Definition |
|---|---|
| **Live Operational Source** | `app.grievances` (joined to `app.departments`, `app.category_master`, `app.jurisdictions`, `app.grievance_status_history`), strictly filtered by PostgreSQL RLS and `app.staff_assignments`. |
| **Synthetic Historical Source** | `app.historical_grievances` (`data_origin = 'SYNTHETIC_DEMO'`). Always returned in a separate `synthetic_historical` block and **never** combined into live operational totals. |
| **Excluded Drafts** | Live grievances with `status = 'DRAFT'` are excluded from all intake, backlog, and resolution metrics because they have not been submitted by citizens. |
| **Small-Count Suppression** | Subgroup breakdown cells (category distribution, jurisdiction backlog breakdown) and sensitive-case counts with `1 <= count < 5` are suppressed (`value = null`, `suppressed = true`) to prevent re-identification. `0` is not suppressed. |
| **Department Attribution** | Current `app.grievances.department_id`. Reassignments are reflected under the currently accountable department. |

---

## 2. Metric Definitions

### A. Grievance Intake

#### A1. `total_intake` (Total Grievances Received)
- **Definition:** Total submitted live grievances attributed to the authorized department(s) created within the selected time window.
- **Numerator:** `COUNT(DISTINCT g.id)` where `g.status <> 'DRAFT'` and `g.created_at` falls within `[date_from, date_to]`.
- **Denominator:** N/A (count metric).
- **Eligible Grievance Population:** Non-draft rows in `app.grievances` visible to the authenticated actor under RLS.
- **Time Window:** `g.created_at >= date_from_start` and `g.created_at < date_to_end_exclusive` (unbounded if no date filter is supplied).
- **Excluded Records:** `status = 'DRAFT'`; records outside actor's `staff_assignments` scope; records outside `[date_from, date_to]`.
- **Data Source:** `app.grievances` (`LIVE_OPERATIONAL`).
- **Calculation Method:** SQL `COUNT(*) FILTER (WHERE g.status <> 'DRAFT')`.
- **Availability:** **Live** (when operational rows exist in `app.grievances`).

#### A2. `department_intake` (Department-Wise Intake)
- **Definition:** `total_intake` grouped by `g.department_id`.
- **Numerator / Denominator / Window / Exclusions:** Same as `total_intake`, grouped by `department_id`.
- **Data Source:** `app.grievances` + `app.departments` (`LIVE_OPERATIONAL`).
- **Availability:** **Live**.

#### A3. `category_distribution` (Category Distribution)
- **Definition:** Count of eligible intake grievances grouped by `g.category_id` (`app.category_master.category_name`).
- **Excluded Records:** `status = 'DRAFT'`. Cells with `1 <= count < 5` are suppressed (`suppressed = true`).
- **Data Source:** `app.grievances` + `app.category_master` (`LIVE_OPERATIONAL`).
- **Availability:** **Live** (with small-count suppression `k = 5`).

---

### B. Backlog

#### B1. `active_backlog` (Current Active Backlog)
- **Definition:** Non-draft grievances currently in non-terminal canonical statuses.
- **Numerator:** `COUNT(*)` where `g.status NOT IN ('DRAFT', 'RESOLVED', 'CLOSED')`.
- **Denominator:** N/A (count metric).
- **Eligible Grievance Population:** All authorized non-draft grievances within the selected filters (`department_ids`, `category`, `jurisdiction`, and `created_at` window if applied).
- **Time Window:** Point-in-time current state of grievances matching the applied filters.
- **Excluded Records:** `DRAFT`, `RESOLVED`, `CLOSED`.
- **Data Source:** `app.grievances` (`LIVE_OPERATIONAL`).
- **Availability:** **Live**.

#### B2. `unassigned_backlog` (Unassigned Active Backlog)
- **Definition:** Active backlog grievances that do not currently have an assigned officer.
- **Numerator:** `COUNT(*)` where `g.status NOT IN ('DRAFT', 'RESOLVED', 'CLOSED')` AND `g.assigned_officer_id IS NULL`.
- **Denominator:** N/A (count metric).
- **Data Source:** `app.grievances` (`LIVE_OPERATIONAL`).
- **Availability:** **Live**.

#### B3. `backlog_by_priority` (Backlog by Priority)
- **Definition:** Active backlog (`status NOT IN ('DRAFT', 'RESOLVED', 'CLOSED')`) grouped by `g.priority` (`CRITICAL`, `HIGH`, `MEDIUM`, `LOW`, or `UNSPECIFIED` if null/legacy).
- **Data Source:** `app.grievances` (`LIVE_OPERATIONAL`).
- **Availability:** **Live**.

#### B4. `backlog_by_jurisdiction` (Backlog by Jurisdiction)
- **Definition:** Active backlog grouped by `g.jurisdiction_id` (`app.jurisdictions.name`).
- **Excluded Records:** `DRAFT`, `RESOLVED`, `CLOSED`. Subgroup cells with `1 <= count < 5` are suppressed (`suppressed = true`).
- **Data Source:** `app.grievances` + `app.jurisdictions` (`LIVE_OPERATIONAL`).
- **Availability:** **Live** (with small-count suppression `k = 5`).

---

### C. Resolution

#### C1. `resolved_only_count` and `closed_count` (`RESOLVED` vs `CLOSED`)
- **Definition:** Distinct counts of grievances currently in `RESOLVED` (awaiting citizen confirmation/closure or auto-close) versus `CLOSED` (finalized).
- **Numerator:**
  - `resolved_only_count`: `COUNT(*) FILTER (WHERE g.status = 'RESOLVED')`
  - `closed_count`: `COUNT(*) FILTER (WHERE g.status = 'CLOSED')`
  - `resolved_or_closed_count`: `COUNT(*) FILTER (WHERE g.status IN ('RESOLVED', 'CLOSED'))`
- **Reopened Handling:** A grievance with current `status = 'REOPENED'` is **not** counted in `resolved_only_count` or `closed_count`; it is counted in `active_backlog` and tracked in `reopened_count` without double-counting.
- **Data Source:** `app.grievances` (`LIVE_OPERATIONAL`).
- **Availability:** **Live**.

#### C2. `resolution_rate_pct` (Cohort Resolution Rate)
- **Definition:** Percentage of the eligible intake cohort (`created_at` within the selected window, excluding `DRAFT`) that is currently in `RESOLVED` or `CLOSED` status.
- **Numerator:** `COUNT(*) FILTER (WHERE g.status IN ('RESOLVED', 'CLOSED'))` within the intake cohort.
- **Denominator:** `total_intake` (`COUNT(*) FILTER (WHERE g.status <> 'DRAFT')`) within the exact same intake cohort.
- **Why Cohort-Based:** Computing resolution rate over the same `created_at` cohort prevents >100% rates caused by resolving older cases from prior periods during a low-intake period.
- **Excluded Records:** `DRAFT`; when `total_intake = 0`, `resolution_rate_pct` is `null` (undefined).
- **Data Source:** `app.grievances` (`LIVE_OPERATIONAL`).
- **Availability:** **Live** (when `total_intake > 0`).

#### C3. `avg_resolution_hours`, `median_resolution_hours`, `p90_resolution_hours`
- **Definition:** Elapsed wall-clock hours from `g.created_at` to `g.resolved_at` for resolved/closed grievances with valid timestamps.
- **Eligible Population:** `g.status IN ('RESOLVED', 'CLOSED')` AND `g.resolved_at IS NOT NULL` AND `g.resolved_at >= g.created_at`.
- **Excluded Records:**
  - Grievances not in `RESOLVED`/`CLOSED` (including `REOPENED`).
  - Grievances with `resolved_at IS NULL` (tracked in `data_quality.missing_resolved_timestamp_count`).
  - Grievances with `resolved_at < created_at` (tracked in `data_quality.invalid_timestamp_count`).
- **Calculation Method:**
  - `avg_resolution_hours`: SQL `AVG(EXTRACT(EPOCH FROM (g.resolved_at - g.created_at)) / 3600.0)`
  - `median_resolution_hours`: SQL `PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (g.resolved_at - g.created_at)) / 3600.0)`
  - `p90_resolution_hours`: SQL `PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY ...)` — **only reported when `eligible_duration_count >= 5`**; otherwise `null` with an insufficient-sample warning.
- **Data Source:** `app.grievances` (`LIVE_OPERATIONAL`).
- **Availability:** **Live** (when eligible records exist; P90 requires `>= 5` eligible records).

---

### D. SLA (Pending O5 Integration)

#### D1. `sla_compliance_rate_pct`
- **Definition:** Percentage of eligible grievances resolved within their department's working-day SLA target calculated using `app.department_sla_calendars` and `app.holiday_calendars`.
- **Data Source:** Requires O5 Working-Day SLA Engine (not yet integrated).
- **Calculation Method:** **Unavailable** — simple calendar-day subtraction (`resolved_at - created_at <= sla_days`) is explicitly prohibited because it ignores department working days, 24x7 exemptions, and state/regional holidays.
- **Availability:** **Unavailable** (`status = 'unavailable'`, reason: pending O5).

#### D2. `sla_breach_count`
- **Definition:** Count of grievances breaching working-day SLA targets under O5 calendar rules.
- **Availability:** **Unavailable** (pending O5).

#### D3. `overdue_timestamp_count` (Raw `sla_due_at` Past-Due Indicator)
- **Definition:** Count of active non-terminal grievances where `g.sla_due_at IS NOT NULL AND g.sla_due_at < now()`.
- **Note:** This is a raw timestamp indicator reused from O7/O8, **not** an O5 SLA compliance rate.
- **Availability:** **Live** (as a backlog timestamp indicator only, when `sla_due_at` is populated).

---

### E. Workload (Non-Performance Indicators)

#### E1. `assigned_active_count` vs `unassigned_backlog`
- **Definition:** Active non-draft grievances with `assigned_officer_id IS NOT NULL` versus `assigned_officer_id IS NULL`.
- **Interpretation Guardrail:** Workload volume is an operational capacity indicator from O8 and **is not** a measure of officer or department performance.
- **Availability:** **Live**.

---

### F. Data Quality

#### F1. `missing_resolved_timestamp_count`
- **Definition:** Count of `RESOLVED` or `CLOSED` grievances where `g.resolved_at IS NULL`.
- **Availability:** **Live**.

#### F2. `invalid_timestamp_count`
- **Definition:** Count of grievances where `g.resolved_at < g.created_at` or `g.closed_at < g.created_at`.
- **Availability:** **Live**.

#### F3. `missing_jurisdiction_count`
- **Definition:** Count of non-draft grievances where `g.jurisdiction_id IS NULL`.
- **Availability:** **Live**.

#### F4. `reopened_count`
- **Definition:** Count of non-draft grievances currently in `REOPENED` status or having at least one `to_status = 'REOPENED'` entry in `app.grievance_status_history`.
- **Availability:** **Live**.
