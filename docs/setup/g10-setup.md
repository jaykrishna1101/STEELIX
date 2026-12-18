# G10 — Time-based Geographic Views Setup & Verification Guide

## 1. Prerequisites
- Base branch: `feat/G9-department-service-area-visualization` (`4ce9f89c5c28b4c8002f0b078b710bb61d89b655`)
- Backend `.venv` and frontend `node_modules`
- **Do not** import boundary data or apply migrations to hosted Supabase.

## 2. Verification Commands
### Backend
```powershell
cd backend
.\.venv\Scripts\python.exe -m ruff check app tests
.\.venv\Scripts\python.exe -m ruff format --check app tests
.\.venv\Scripts\python.exe -m pytest tests/test_g10_temporal_geo.py -v
```

### Frontend
```powershell
cd frontend
npx eslint .
npx tsc --noEmit
npm run build
npx vitest run src/features/location/g10TemporalGeo.test.tsx
```

## 3. Migration Status
No new database migrations are required or applied; G10 operates on existing `app.grievances`, `app.historical_grievances`, `app.jurisdictions`, and `app.staff_assignments` tables.
