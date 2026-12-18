# O13 Setup Guide — Priority Work Queue

## 1. Prerequisites
- Stacked on verified O7 branch (`feat/O7-department-work-queue`, commit `69661c1`).
- Migrations `20261127000100` through `20261127000800` provide `app.grievances.priority`, `sla_due_at`, and queue indexes. **No new SQL migration is required.**

## 2. Accessing the Priority Queue Route
- `/officer` or `/officer/queue` renders the O7 Department Work Queue.
- `/officer/priority` renders the O13 Priority Work Queue (with header switcher links between Work Queue and Priority Queue inside the Officer Portal).
- Citizen portal at `/` remains completely untouched.

## 3. Verification Commands

### Backend
```bash
cd Project/hackfusion-grievance-platform/backend
.venv\Scripts\python.exe -m ruff check app tests
.venv\Scripts\python.exe -m ruff format --check app/schemas/officer_queue.py app/services/officer_queue_service.py app/api/v1/officer_queue.py tests/test_o7_officer_queue.py tests/test_o13_priority_queue.py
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

## 4. Integration Assumptions for Developer B
1. Consolidated O1 officer shell routes can embed `<OfficerWorkQueuePage />` and `<OfficerPriorityQueuePage />` directly or pass `onOpenCase` / navigation callbacks.
2. Live staff testing requires real accounts provisioned in `app.staff_assignments` via `app.provision_staff_assignment(...)`.
