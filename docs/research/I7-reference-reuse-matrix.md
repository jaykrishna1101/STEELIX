# I7 — Reference & Reuse Matrix

| Component / Pattern | Reused From | Purpose in I7 |
|---|---|---|
| IndexedDB lifecycle & sanitization | `frontend/src/features/offline-drafts/offlineDraftStorage.ts` (C7) | Bounded, versioned IndexedDB outbox with explicit storage failure handling |
| `CreateGrievanceRequest` & `app.grievances` | `backend/app/schemas/citizen.py`, `20261127000500_app_grievances_and_privacy.sql` | Strict payload validation and server-side grievance persistence |
| `app.staff_assignments` | `20261127000400_app_users_and_staff.sql` | Fail-closed staff identity, role, department, and jurisdiction scope |
| C1 MIME & size allowlist | C1 Evidence Upload specification (`image/jpeg`, `image/png`, `image/webp`, `application/pdf`, 10 MiB) | Client-side pre-check and server-side attachment metadata validation |
| `open_rls_transaction` & `get_current_citizen` | `backend/app/core/database.py`, `backend/app/core/auth.py` | Authenticated RLS DB transactions |
