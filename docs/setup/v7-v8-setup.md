# V7 + V8 — Historical Trend Analysis & Department Scorecards Setup

## 1. Routes
- **Backend APIs:**
  - `GET /api/v1/officer/analytics/trends` (V7 Historical Trend Analysis)
  - `GET /api/v1/officer/analytics/scorecards` (V8 Department Scorecards)
- **Frontend Routes:**
  - `/officer/trends` (`OfficerTrendsPage.tsx`)
  - `/officer/scorecards` (`DepartmentScorecardsPage.tsx`)

## 2. Verification
- Backend: `.venv\Scripts\python.exe -m ruff check app tests`, `.venv\Scripts\python.exe -m pytest -v`
- Frontend: `npx eslint .`, `npx tsc --noEmit`, `npm run build`, `npx vitest run --maxWorkers=1`
