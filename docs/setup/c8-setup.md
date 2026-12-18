# C8 Setup Guide — Citizen–Department Communication

## 1. Prerequisites
- Completed M1 baseline (`origin/master` commit `1605406` or later).
- Python virtual environment in `backend/.venv` and Node/pnpm packages in `frontend/`.
- **Important:** Migration SQL is provided at `supabase/migrations/20261129000200_c8_grievance_communication.sql` and has **not** been applied automatically to the live Supabase project.

## 2. Applying the Database Migration (Database Owner Step)
Review `supabase/migrations/20261129000200_c8_grievance_communication.sql`, then apply during feature consolidation / database rollout:

```bash
supabase db push
```

Or execute `20261129000200_c8_grievance_communication.sql` against the target Postgres/Supabase database after `20261127000100` through `20261127000800`.

## 3. Verifying Locally (No Live DB Mutation Required)

### Backend Checks
```bash
cd Project/hackfusion-grievance-platform/backend
.venv\Scripts\python.exe -m ruff check app tests
.venv\Scripts\python.exe -m ruff format --check app tests
.venv\Scripts\python.exe -m pytest -q
```

### Frontend Checks
```bash
cd Project/hackfusion-grievance-platform/frontend
npx eslint .
npx tsc --noEmit
npx vitest run --maxWorkers=1
npm run build
```

## 4. Integrating Officer Portal UI (For Developer B — O1/O2)
1. Provision staff accounts in `app.staff_assignments` via `app.provision_staff_assignment(...)` (migration `0004`).
2. Reuse `GrievanceCommunicationThread` or bind the O2 Grievance Inspection panel to:
   - `GET /api/v1/officer/grievances/{grievance_id}/messages`
   - `POST /api/v1/officer/grievances/{grievance_id}/messages`
   - `POST /api/v1/officer/grievances/{grievance_id}/messages/{message_id}/read`
   - `GET /api/v1/officer/grievances/{grievance_id}/internal-notes`
   - `POST /api/v1/officer/grievances/{grievance_id}/internal-notes`
