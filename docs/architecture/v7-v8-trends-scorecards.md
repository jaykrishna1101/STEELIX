# V7 + V8 — Historical Trend Analysis & Department Scorecards Architecture

## 1. Authoritative Metric Reuse (O15)

V7 (Historical Trend Analysis) and V8 (Department Scorecards) reuse `METRIC_DEFINITIONS`, `O5_UNAVAILABLE_REASON`, `SMALL_COUNT_SUPPRESSION_THRESHOLD` (`k = 5`), `_load_active_staff_scope`, and `_build_scope_predicates`:
- **V8 Department Scorecards** delegates directly to `officer_performance_service.get_department_performance_comparison(...)` so scorecard values are 100% identical to O15 without duplicating SQL.
- **V7 Historical Trends** executes time-bucketed PostgreSQL `DATE_TRUNC('day' | 'week' | 'month', ...)` queries using the exact same O15 population rules:
  - Excludes `DRAFT` from `LIVE_OPERATIONAL` intake/backlog/resolution.
  - Keeps `RESOLVED` and `CLOSED` distinct.
  - Counts `REOPENED` once without double-counting.
  - Computes cohort `resolution_rate_pct` with `NULLIF(intake_count, 0)` (returns `null` on zero denominator).
  - Never fabricates points for dates/periods with no source data.
  - Keeps `SYNTHETIC_DEMO` (`app.historical_grievances`) strictly separate from `LIVE_OPERATIONAL` (`app.grievances`).

---

## 2. Scorecard Governance (V8)

- Each scorecard presents every metric with its `metric_id`, `label`, `definition`, `numerator`, `denominator`, `data_provenance`, and `availability` (`live` | `unavailable`).
- **No Arbitrary Composite Score or Ranking:** V8 does not invent weighted grades, composite scores, or department rankings.
- **Supervisor-Only Cross-Department Comparison:** Ordinary officers see only their authorized department; supervisors see comparisons across their authorized departments.
- **Unavailable O5 SLA Metrics:** `sla_compliance_rate_pct` and `sla_breach_count` are explicitly shown as `unavailable` until O5 working-day SLA calendars are integrated.

---

## 3. Database & Migration Policy

No new database tables or migrations are required. Existing tables and indexes (`idx_grievances_queue_scope`, `idx_staff_assignments_user_active`) are reused.
