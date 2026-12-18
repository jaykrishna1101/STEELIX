# I5 — Authorised PDF, Excel (XLSX) and CSV Report Export Architecture

## Overview
I5 delivers authorised, P1-audited report exports in CSV, XLSX, and PDF formats under `/api/v1/reports/exports/*`, reusing O15 (`officer_performance_service`) and V6–V9 (`officer_pivot_service`, `officer_trends_scorecards_service`) directly so exported figures reconcile 100% with dashboard views.

## Security & Governance
- **P6 + O1/O2 Authorization:** Requires authenticated staff scope (`_load_active_staff_scope`) and active P6 export policy (`p6_export_policy_enabled=True`, failing closed `503` when unavailable). Cross-department reports (`o15_department_performance`, `v8_department_scorecards` without `department_id`) require `supervisor` or `admin` role (`403` for single-department officers or citizens).
- **Per-Report Field Allowlists (`REPORT_FIELD_ALLOWLISTS`):** Rejects arbitrary column selection (`400`) and excludes all citizen PII, exact GPS, attachments, internal notes, and credentials.
- **Mandatory P1 Audit Trail:** Calls `record_audit_event(..., allow_unprovisioned_fallback=False)` with `export_id`, `actor_role`, `report_id`, `export_format`, `selected_fields`, `row_count`, and `correlation_id` (never exported rows). If P1 fails, export creation aborts (`503`).
- **Format & Delivery Hardening:**
  - Formula-injection neutralization (`=`, `+`, `-`, `@`, `\t`, `\r` prefixed with `'`) in CSV and XLSX.
  - Pure-Python stdlib OOXML `.xlsx` generation (no extra dependencies) and `fpdf2` PDF generation with safe text escaping.
  - Sanitized filenames (`loksuno-<safe>.{csv,xlsx,pdf}`), `Cache-Control: no-store, private`, `X-Content-Type-Options: nosniff`, owner re-verification on download (`403`), and short-lived TTL (`300s`, `410 Gone` on expiry).
