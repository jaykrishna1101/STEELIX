# LokSuno — Main Feature Inventory (`origin/master`)

- **Inspected Stable Branch:** `origin/master` (`1605406c7d91c03140bbc466bda96f93a728570a`)
- **Remote Default (`origin/HEAD`):** `refs/remotes/origin/master`
- **Audit Scope:** Strictly reflects what is actually implemented and wired in `origin/master` (`1605406`), NOT what exists on unmerged feature branches or as unapplied/unconnected DB schema tables.

---

## Mandatory Main Feature Inventory Table

| Feature | Present in main? |
|---|---|
| C1 — Secure Evidence Upload | No |
| C4 — Multilingual Citizen Interface | Yes |
| C7 — Offline Drafts | No |
| C8 — Citizen-Department Communication | No |
| C9 — Resolution Feedback and Dispute | No |
| C11 — Downloadable Grievance Receipt | Yes |
| C12 — Accessibility Controls | Yes |
| G1 — GPS/Map Pin Picker | No |
| G5 — Multiple Map Layers | No |
| G6 — Geo Heatmaps and Clustering | No |
| G9 — Department Service-Area Visualisation | No |
| G10 — Time-Based Geographic Views | No |
| O1 — Officer Dashboard and Authentication | No |
| O2 — Assignment Foundation | No |
| O3 — Status Transition Engine | No |
| O5 — Working-Day SLA Engine | No |
| O7 — Department Work Queue | No |
| O8 — Officer Workload Distribution | No |
| O13 — Priority Work Queue | No |
| O15 — Department Performance Comparison | No |
| O16 — Officer Workload Calendar | No |
| P1 — Immutable Audit Foundation | No |
| P2 — Before/After Audit Comparison | No |
| P3 — Consent Records | No |
| P4 — Anonymisation | No |
| P5 — Image Evidence Redaction | No |
| P6 — Roles and Permissions | Partial |
| P8 — Data Retention | No |
| P9 — Complaint Correction History | No |
| V6 — Interactive Pivot Reports | No |
| V7 — Historical Trend Analysis | No |
| V8 — Department Scorecards | No |
| V9 — Analytics Drill-down | No |
| I7 — Offline Field-Staff Capture | No |
| C10 — Citizen Activity Timeline | No |
| G7 — Geographical Area Selection | No |
| G8 — Radius-Based Search | No |
| I2 — Geocoding Provider | No |
| I8 — Verified Map Data | No |

---

## Notes on Baseline `origin/master` (`1605406`)

- **Implemented in `origin/master`:**
  - **C4 — Multilingual Citizen Interface (`Yes`):** `LanguageSelector.tsx`, `i18n.ts`, and `en`/`hi`/`mr` locale catalogs are present and wired.
  - **C11 — Downloadable Grievance Receipt (`Yes`):** `backend/app/services/receipt_service.py` (using `fpdf2` + `NotoSansDevanagari`), `ReceiptDownloadButton.tsx`, and citizen receipt endpoint are present and wired.
  - **C12 — Accessibility Controls (`Yes`):** `AccessibilityContext.tsx`, `AccessibilityDialog.tsx`, and `AccessibilitySettingsPanel.tsx` are present and wired.
  - **P6 — Roles and Permissions (`Partial`):** Baseline Supabase migrations `0004` (`app.staff_assignments`, `user_profiles`) and `0008` (`indexes_grants_and_rls.sql`) define citizen/officer/supervisor/admin RLS primitives, while officer API routes/UI are not wired in `origin/master`.
- **Database Schema Prepared Without API/UI Wiring (`No`):**
  - Migrations `0005`–`0007` define tables (`app.grievance_attachments`, `app.grievance_locations`, `app.department_sla_calendars`, `app.holiday_calendars`, `app.audit_events`, `app.incidents`), but no feature APIs or UI components are connected in `origin/master`.
