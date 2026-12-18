# V6 + V9 — Interactive Pivot Reports & Analytics Drill-down Setup

## 1. Routes
- **Backend APIs:**
  - `GET /api/v1/officer/analytics/pivot` (V6 Interactive Pivot Report)
  - `GET /api/v1/officer/analytics/pivot/drilldown` (V9 Bounded Non-PII Drill-down)
- **Frontend Route:** `/officer/pivot`
  - Accessible from the Officer Portal navigation bar (`Pivot`).

## 2. Verification
- Backend: `.venv\Scripts\python.exe -m ruff check app tests`, `.venv\Scripts\python.exe -m pytest -v`
- Frontend: `npx eslint .`, `npx tsc --noEmit`, `npm run build`, `npx vitest run --maxWorkers=1`
