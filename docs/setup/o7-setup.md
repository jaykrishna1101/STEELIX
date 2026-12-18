# O7 Setup Guide — Department Work Queue

## 1. Prerequisites
- Verified `origin/master` baseline (`1605406` or later).
- Existing migrations `20261127000100` through `20261127000800` already contain `app.staff_assignments`, `app.grievances`, queue indexes, and officer/supervisor RLS policies. **No additional SQL migration is required for O7.**
- Python virtual environment (`backend/.venv`) and frontend Node/pnpm setup (`frontend/node_modules`).

## 2. Accessing the Officer Queue Route in Frontend
- Citizen Portal remains at `/` (`CitizenPortal`) untouched.
- Officer Work Queue renders at `/officer` or `/officer/queue` (`OfficerWorkQueuePage`).
- Users signing in via Supabase Magic Link who do not yet have an active row in `app.staff_assignments` are safely denied (`403`) with zero fabricated queue records shown.

## 3. Verification Commands

### Backend
```bash
cd Project/hackfusion-grievance-platform/backend
.venv\Scripts\python.exe -m ruff check app tests
.venv\Scripts\python.exe -m ruff format --check app/schemas/officer_queue.py app/services/officer_queue_service.py app/api/v1/officer_queue.py app/main.py tests/test_o7_officer_queue.py
.venv\Scripts\python.exe -m pytest -v
```

### Frontend
```bash
cd Project/hackfusion-grievance-platform/frontend
npx eslint .
npx tsc --noEmit
npx vitest run --maxWorkers=1
npm run build
```

## 4. Connecting Developer B's O1 / O2 Workflows
1. Provision staff accounts in `app.staff_assignments` via `app.provision_staff_assignment(...)` (migration `0004`).
2. Pass `onOpenCase={(trackingRef) => ...}` into `<OfficerWorkQueuePage />` once O2 implements full officer case inspection & assignment screens.
