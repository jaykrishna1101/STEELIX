# P2 — Before/After Audit Comparison Setup & Verification Guide

## 1. Prerequisites

- Branch: `feat/P2-before-after-audit-comparison` (stacked on `feat/O16-officer-workload-calendar`)
- No new database migrations required; P2 consumes the typed `P1AuditEventProvider` contract and returns `provider_status: "unavailable"` until Developer B's P1 audit foundation is connected.

## 2. Routes

- **Backend API:** `GET /api/v1/officer/grievances/{ref_or_id}/audit-comparison`
  - Query params: `event_type`, `actor_type`, `field_name`, `date_from`, `date_to`, `limit` (1..100), `offset` (>=0)
- **Frontend Route:** `/officer/audit`
  - Also embeddable as `AuditComparisonPanel` inside future O2 case inspection views.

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
