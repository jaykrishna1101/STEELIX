# O5 — Canonical SLA Calculation Engine API Contract

## Purpose

Computes deterministic SLA resolution and critical-acknowledgment deadlines using `Asia/Kolkata` local calendars, `app.department_sla_calendars` (`working_days`, `is_24x7_exempt`, `calendar_version`), and `app.holiday_calendars` (`MAHARASHTRA_STATE`).

## Rules

- **Standard departments (`is_24x7_exempt = false`):** Counts only dates whose ISO weekday (`1=Mon .. 7=Sun`) is present in `working_days` and not listed in `holiday_calendars`.
- **24x7 exempt departments (`is_24x7_exempt = true`):** Counts every calendar day including weekends and public holidays.
- **Critical acknowledgment (`priority = 'CRITICAL'`):** `critical_ack_due_at` is always computed on a **24x7 wall-clock** basis (`+ 4 hours`), independent of weekends and holidays.
- **Health statuses:** `ON_TRACK`, `APPROACHING_DUE` (within 24h), `OVERDUE`, `RESOLVED_ON_TIME`, `RESOLVED_LATE`.

## Endpoints

### `GET /api/v1/officer/grievances/{ref_or_id}/sla`

Returns computed SLA breakdown, calendar metadata, holidays skipped, remaining hours, and current health state for an accessible grievance.

### `POST /api/v1/officer/sla/preview`

Simulates SLA deadlines for any `department_id`, `category_id` (or `sla_days`), `priority`, and `submitted_at` timestamp.
