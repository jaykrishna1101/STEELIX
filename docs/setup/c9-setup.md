# C9 Setup Guide — Resolution Feedback & Dispute Workflow

## 1. Prerequisites
- Verified `origin/master` baseline (`1605406` or later).
- Python virtual environment (`backend/.venv`) and Node/pnpm frontend dependencies (`frontend/node_modules`).
- **Database note:** `supabase/migrations/20261129000300_c9_resolution_feedback_dispute.sql` is unapplied and must be reviewed and applied by the database owner before live Supabase queries run against C9 tables.

## 2. Applying the Database Migration (Database Owner Step)
```bash
supabase db push
```
Ensure `20261127000100` through `20261127000800` are present before executing `20261129000300_c9_resolution_feedback_dispute.sql`.

## 3. Local Verification Commands (No Live DB Mutation)

### Backend
```bash
cd Project/hackfusion-grievance-platform/backend
.venv\Scripts\python.exe -m ruff check app tests
.venv\Scripts\python.exe -m ruff format --check app/schemas/feedback_dispute.py app/services/feedback_dispute_service.py app/api/v1/citizen.py tests/test_c9_feedback_dispute.py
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

## 4. Wiring Developer B's O3 Canonical Transition Engine (Future Step)
Replace the default `PendingO3TransitionAdapter` in `backend/app/services/feedback_dispute_service.py` with Developer B's canonical O3 transition service implementing `CanonicalTransitionPort` once O3 endpoints and staff review UI land on integration.
