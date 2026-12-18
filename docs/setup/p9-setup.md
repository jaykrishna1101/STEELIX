# P9 — Complaint Correction History Setup & Verification Guide

## 1. Migration Status
- File: `supabase/migrations/20261130000900_app_grievance_correction_requests.sql`
- **Status:** Prepared and documented; **NOT** applied to hosted Supabase (requires DB owner approval).

## 2. API Endpoints
- Citizen:
  - `POST /api/v1/grievances/{ref_or_id}/correction-requests`
  - `GET /api/v1/grievances/{ref_or_id}/correction-history`
  - `POST /api/v1/grievances/{ref_or_id}/correction-requests/{request_id}/cancel`
- Officer / Supervisor:
  - `GET /api/v1/officer/correction-requests`
  - `POST /api/v1/officer/correction-requests/{request_id}/approve`
  - `POST /api/v1/officer/correction-requests/{request_id}/reject`

## 3. Verification Commands
- Backend: `.venv\Scripts\python.exe -m ruff check app tests`, `.venv\Scripts\python.exe -m pytest -v`
- Frontend: `npx eslint .`, `npx tsc --noEmit`, `npm run build`, `npx vitest run --maxWorkers=1`
