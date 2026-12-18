# G9 — Department Service-Area Visualisation Setup & Verification Guide

## 1. Prerequisites
- Base branch: `feat/G6-geo-heatmaps-clustering` (`d2b1b20a2c41d9411d246eb4d5ab0c6818246ba7`)
- Backend Python virtual environment (`backend/.venv`)
- Frontend Node dependencies (`frontend/node_modules`)
- **Do not** apply any unapplied migrations or import OSM boundaries into hosted Supabase.

## 2. Local Verification Commands
### Backend
```powershell
cd backend
.\.venv\Scripts\python.exe -m ruff check app tests
.\.venv\Scripts\python.exe -m ruff format --check app tests
.\.venv\Scripts\python.exe -m pytest tests/test_g9_service_areas.py -v
```

### Frontend
```powershell
cd frontend
npx eslint .
npx tsc --noEmit
npm run build
npx vitest run src/features/location/g9ServiceAreas.test.tsx
```

## 3. Source-Data Availability Status
- `app.departments`: Populated with 20 departments.
- `app.department_jurisdictions`: Contains 320 uniform synthetic links (20 departments × 16 talukas); treated as **unverified synthetic uniform mapping** by `PostgresServiceAreaProvider`.
- `app.jurisdictions.boundary`: `NULL` unless verified boundary geometries are imported; OSM boundaries are reference-only.
- **Result:** In the current environment without authoritative department polygons, the G9 UI and API cleanly display the unavailable state and provenance notice rather than fabricating departmental coverage.
