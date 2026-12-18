# I7 — Offline Field-Staff Capture Setup & Verification Guide

## 1. Prerequisites
- Base branch: `feat/C7-offline-drafts` (`24dcf8c2f5f348e9933be070c41254b36955a314`)
- Backend `.venv` and frontend `node_modules`
- **Do not** apply migrations or create storage buckets on hosted Supabase.

## 2. Verification Commands
### Backend
```powershell
cd backend
.\.venv\Scripts\python.exe -m ruff check app tests
.\.venv\Scripts\python.exe -m ruff format --check app tests
.\.venv\Scripts\python.exe -m pytest tests/test_i7_field_capture.py -v
```

### Frontend
```powershell
cd frontend
npx eslint .
npx tsc --noEmit
npm run build
npx vitest run src/features/field-capture/i7FieldCapture.test.tsx src/features/offline-drafts/offlineDrafts.test.tsx
```
