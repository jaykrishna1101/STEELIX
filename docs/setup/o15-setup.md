# O15 — Department Performance Comparison Setup & Verification Guide

## 1. Prerequisites

- Branch: `feat/O15-department-performance-comparison` (stacked on `feat/O8-officer-workload-distribution`)
- Backend Python environment: `Project/hackfusion-grievance-platform/backend/.venv`
- Frontend Node/pnpm environment: `Project/hackfusion-grievance-platform/frontend`
- No new database migrations are required for O15; existing migrations `20261127000100` through `20261127000800` provide all required tables and indexes.

## 2. Routes

- **Backend API:** `GET /api/v1/officer/analytics/department-performance`
  - Query params: `date_from`, `date_to`, `department_ids` (repeatable UUID), `metrics` (repeatable metric ID), `category`, `jurisdiction_id`
- **Frontend Route:** `/officer/performance`
  - Linked from the Officer Portal navigation bar (`Work Queue`, `Priority Queue`, `Workload`, `Performance`).
  - Drill-in links navigate to `/officer?department_id=...&category=...&jurisdiction_id=...&date_from=...&date_to=...` where O7 enforces full queue authorization.

## 3. Running Verification

### Backend
```bash
cd Project/hackfusion-grievance-platform/backend
.venv\Scripts\python.exe -m ruff check app tests
.venv\Scripts\python.exe -m ruff format --check app tests
.venv\Scripts\python.exe -m pytest -v
```

### Frontend
```bash
cd Project/hackfusion-grievance-platform/frontend
npx eslint .
npx tsc --noEmit
npm run build
npx vitest run --maxWorkers=1
```

## 4. Live Database Verification Status

Mocked unit and integration tests validate SQL generation, cohort definitions, authorization checks, small-count suppression, and UI rendering. End-to-end verification against live Supabase requires Developer B's O1/O2 staff account provisioning and O5 SLA engine integration.
