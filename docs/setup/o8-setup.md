# O8 Setup Guide — Officer Workload Distribution

## 1. Prerequisites
- Stacked on verified O13 branch (`feat/O13-priority-work-queue`, `4a7f722`) and O7 (`69661c1`).
- Relies strictly on existing schema migrations (`20261127000100`–`20261127000800`). **No new migration is needed.**

## 2. Frontend Route
- `/officer/workload` renders `OfficerWorkloadDashboard`.
- Header switcher lets authorized staff switch cleanly between `/officer` (`Work Queue`), `/officer/priority` (`Priority Queue`), and `/officer/workload` (`Workload`).

## 3. Verification Commands

### Backend
```bash
cd Project/hackfusion-grievance-platform/backend
.venv\Scripts\python.exe -m ruff check app tests
.venv\Scripts\python.exe -m ruff format --check app/schemas/officer_workload.py app/services/officer_workload_service.py app/api/v1/officer_workload.py app/main.py tests/test_o8_officer_workload.py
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

## 4. Integrating Developer B's O2 Staff Directory
Replace `_officer_display_label(...)` in `backend/app/services/officer_workload_service.py` with an authorized O2 staff-directory lookup once colleague display names are exposed cleanly via server-side scope, flipping `directory_available` to `True`.
