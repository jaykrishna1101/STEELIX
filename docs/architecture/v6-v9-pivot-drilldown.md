# V6 + V9 — Interactive Pivot Reports & Analytics Drill-down Architecture

## 1. Shared Query & Governance Layer

V6 (Interactive Pivot Reports) and V9 (Analytics Drill-down) share one backend service (`backend/app/services/officer_pivot_service.py`) and DTO module (`backend/app/schemas/officer_pivot.py`), reusing O15 metric definitions (`METRIC_DEFINITIONS` from `officer_performance_service.py`), O7 RLS scoping (`_load_active_staff_scope`, `_build_scope_predicates`), and O15 statistical disclosure control (`SMALL_COUNT_SUPPRESSION_THRESHOLD = 5`).

---

## 2. Validated Dimension, Measure, and Aggregation Allowlists

### Permitted Dimensions (Rows & Columns)
| Dimension ID | Source Column | Label |
|---|---|---|
| `department` | `g.department_id` (`d.department_name`) | Department |
| `category` | `cm.category_id` (`cm.category_name`) | Category |
| `jurisdiction` | `g.jurisdiction_id` (`j.name`) | Jurisdiction |
| `priority` | `g.priority` | Priority |
| `status` | `g.status` | Canonical Status |

`row_dimension` and `col_dimension` (optional) must be in the allowlist and cannot be identical.

### Permitted Measures & Semantically Valid Aggregations
| Measure ID | Valid Aggregations | Definition (Reusing O15) |
|---|---|---|
| `total_intake` | `count` | Non-draft live grievances (`g.status <> 'DRAFT'`) |
| `active_backlog` | `count` | Non-terminal non-draft (`g.status NOT IN ('DRAFT', 'RESOLVED', 'CLOSED')`) |
| `unassigned_backlog` | `count` | Active backlog with `assigned_officer_id IS NULL` |
| `resolved_only_count` | `count` | `g.status = 'RESOLVED'` (distinct from `CLOSED`) |
| `closed_count` | `count` | `g.status = 'CLOSED'` |
| `resolved_or_closed_count` | `count` | `g.status IN ('RESOLVED', 'CLOSED')` |
| `resolution_rate_pct` | `rate` | Cohort resolution rate (`resolved_or_closed_count / total_intake * 100`) |
| `resolution_hours` | `avg`, `median` | `resolved_at - created_at` in hours for `RESOLVED`/`CLOSED` with `resolved_at >= created_at` |
| `sla_compliance_rate_pct` | `rate` | **Unavailable** until O5 working-day SLA engine is integrated |

Any unapproved dimension, measure, or semantically invalid `(measure, aggregation)` pair (e.g. `avg` on `total_intake` or `count` on `resolution_hours`) is rejected with `400`/`422`.

---

## 3. Statistical Disclosure Control & Data Provenance

- **k = 5 Suppression:** Pivot cells where the underlying cell record count satisfies `1 <= cell_count < 5` are masked (`value = null`, `suppressed = true`). Zero (`0`) is not suppressed.
- **Drill-down Privacy Guard:**
  - Drill-down on a suppressed cell (`1 <= cell_count < 5`) is **denied** (`403 Forbidden`) so aggregates never become a privacy bypass into small groups.
  - Drill-down reapplies **all** parent pivot filters (`department_id`, `jurisdiction_id`, `category`, `priority`, `status`, `date_from`, `date_to`, `data_source`) plus the clicked row/column dimension values and measure population predicate (e.g. `active_backlog` filters `status NOT IN ('RESOLVED', 'CLOSED')`).
  - Returns only bounded, non-PII case summaries (`tracking_ref`, `title`, `category_name`, `department_name`, `jurisdiction_name`, `priority`, `canonical_status`, `created_at`, `sla_due_at`, `is_assigned`) — never citizen names, emails, phones, `citizen_user_id`, `raw_complaint_text`, or exact GPS coordinates.
- **Data Provenance Separation:**
  - `LIVE_OPERATIONAL` (`app.grievances` under RLS) and `SYNTHETIC_DEMO` (`app.historical_grievances`) are queried via explicit `data_source` selection and **never** merged into one unlabeled total.
  - Note: Drill-down is supported only for `LIVE_OPERATIONAL` authorized records; `SYNTHETIC_DEMO` is aggregate-only.

---

## 4. Database & Migration Policy

No new database tables or migrations are needed. Existing tables (`app.grievances`, `app.departments`, `app.category_master`, `app.jurisdictions`, `app.historical_grievances`) and indexes (`idx_grievances_queue_scope`, `idx_staff_assignments_user_active`) support all V6/V9 queries.
