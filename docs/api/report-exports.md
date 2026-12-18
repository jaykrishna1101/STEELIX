# I5 — Authorised Report Export API Contract

Base path: `/api/v1/reports/exports`

## Endpoints
- `POST /` — Create an authorised export (`report_id`, `export_format` in `csv|xlsx|pdf`, optional allowlisted `selected_fields`, `filename_prefix`, and V6–V9/O15 `filters`). Returns `201 Created` with `ReportExportMetadataResponse`.
- `GET /{export_id}` — Re-verifies ownership & active staff scope and returns metadata (`403` non-owner, `410` expired).
- `GET /{export_id}/download` — Re-verifies ownership & active staff scope and streams file bytes with `Content-Disposition: attachment`, `Cache-Control: no-store, private`, and `X-Content-Type-Options: nosniff`.

## Supported `report_id` Values & Field Allowlists
- `o15_department_performance`: `department_code`, `department_name`, `data_source`, `total_intake`, `active_backlog`, `unassigned_backlog`, `resolved_or_closed_count`, `resolution_rate_pct`, `median_resolution_hours`, `sla_status`
- `v6_pivot_report`: `row_key`, `row_label`, `col_key`, `col_label`, `data_source`, `value`, `suppressed`
- `v7_historical_trends`: `period_key`, `period_label`, `data_source`, `total_intake`, `resolved_or_closed_count`, `resolution_rate_pct`, `active_backlog`
- `v8_department_scorecards`: `department_code`, `department_name`, `data_source`, `total_intake`, `active_backlog`, `resolved_or_closed_count`, `resolution_rate_pct`, `median_resolution_hours`
