# O16 — Officer Workload Calendar Setup & Verification Guide

## 1. Prerequisites

- Branch: `feat/O16-officer-workload-calendar` (stacked on `feat/O15-department-performance-comparison`)
- No new database migrations required; uses existing `app.grievances`, `app.departments`, `app.category_master`, `app.jurisdictions`, and `app.staff_assignments`.

## 2. Routes

- **Backend API:** `GET /api/v1/officer/workload-calendar`
  - Query params: `start_date`, `end_date` (bounded to max 62 days), `view` (`month` | `week` | `day`), `department_id`, `officer_key`, `priority`, `status`, `jurisdiction_id`, `assigned_scope` (`all` | `assigned_to_me` | `unassigned`)
- **Frontend Route:** `/officer/calendar`
  - Accessible from the Officer Portal header navigation (`Calendar`).

## 3. Verification Commands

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
