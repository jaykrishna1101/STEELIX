# Hybrid Citizen Grievance Experience — UX, Workflow & Reuse Specification

- **Milestone Scope:** Frontend UX and workflow prototype (`C01`–`C16`), using deterministic local/mock adapters isolated from backend/database implementation.
- **Supported Languages:** Marathi (`mr`), Hindi (`hi`), and English (`en`).
- **Category Authority:** `frontend/src/services/categoryMaster.ts` mirrors all 30 categories (`C001`–`C030`), 20 departments (`D001`–`D020`), and 16 Nanded talukas strictly from unchanged `data/source/` CSVs.

---

## 1. Complete Screen Inventory (`C01`–`C16`)

| ID | Screen | Primary Capabilities |
|---|---|---|
| `C01` | Welcome & Language Selection | HackFusion civic branding, Marathi/Hindi/English selector, accessibility quick toggles, undecided auth notice (`DEC-032`), dashboard/intake CTAs. |
| `C02` | Citizen Dashboard | Register grievance CTA, active/resolved/unread counters, recently updated grievances, notification inbox preview, `LOCAL_DRAFT / NOT_SUBMITTED` draft resume/discard. |
| `C03` | New Grievance Introduction | Explains conversational intake, optional evidence/GPS, and mandatory pre-submission structured review. |
| `C04` | Conversational Intake Workspace | **Two-panel desktop / single-column mobile:** Left: dialogue thread, text input, voice Web Speech API + editable transcript preview/sample fallback, quick attachment drawer. Right: progressive structured summary (`complaint_title`, `structured_description`, Category Master classification & department, `incident_date`, `location`, `missing_fields`, completeness bar, `SensitiveNoticeBanner`). |
| `C05` | Location & Supporting Evidence | Approved 16 Nanded taluka selector, manual locality/landmark fields, optional explicit-consent GPS capture with honest denial/unavailable fallback, optional JPG/PNG/WebP/PDF attachment picker with preview and removal. |
| `C06` | Review & Edit Grievance | Preserves `original_complaint` separately from editable structured fields; locks category selection to `CATEGORY_MASTER` (auto-deriving department, SLA days, priority, `sensitive`, `identity_hiding`, `auto_resolution_allowed`); displays explicit `FieldProvenance` badges (`Citizen-provided`, `AI-inferred`, `Category master`). |
| `C07` | Privacy & Consent | Itemizes submitted fields, identity-hiding status, restricted GPS/attachment handling, and requires explicit consent checkbox before submission. |
| `C08` | Submission Processing | Honest UI processing indicator backed by local state transition (zero fabricated agent work). |
| `C09` | Submission Confirmation | Clearly labelled demonstration reference (`HF-DEMO-2026-XXXX`), submission timestamp, category, department, working-day SLA due date (`Asia/Kolkata` convention), link to tracking. |
| `C10` | My Grievances | Filter tabs (`All`, `Active`, `Resolved & closed`), keyword search, status pill, SLA overdue flag, sensitive/identity-hidden badges. |
| `C11` | Grievance Details & Tracking | Lifecycle stepper, full detail projection, SLA working-day progress, related-case notice (never merges separate grievance IDs), transparent activity timeline, contextual actions (`C12` or `C13`). |
| `C12` | Additional Information | Displays officer clarification request, citizen text reply, optional attachments, records transition to `IN_PROGRESS` + updates history & notifications. |
| `C13` | Resolution & Feedback | Shows resolution summary, optional citizen feedback comment, `Confirm resolved -> CLOSED`, or `Request reopen -> C14`. |
| `C14` | Dispute & Reopen | Captures dispute reason, detailed explanation, optional evidence; initiates review workflow (`REOPENED_FOR_REVIEW`) instead of letting clients directly override status. |
| `C15` | Notification Inbox | Persistent localStorage-backed in-app notification stream (`GRIEVANCE_REGISTERED`, `ASSIGNED_OR_UPDATED`, `ADDITIONAL_INFO_REQUESTED`, `GRIEVANCE_RESOLVED`, `GRIEVANCE_REOPENED`), mark-as-read, zero PII/exact GPS inside message copy. |
| `C16` | Profile & Preferences | Modular auth boundary preview (`DEC-032`), language switcher, high-contrast/large-text/reduced-motion accessibility toggles, privacy summary. |

---

## 2. User Journey & Status Lifecycle Diagrams

```mermaid
flowchart LR
    C01["C01 Welcome & Language"] --> C02["C02 Citizen Dashboard"]
    C01 --> C03["C03 Intake Intro"]
    C02 --> C03
    C03 --> C04["C04 Hybrid Conversational Intake"]
    C04 --> C05["C05 Location & Evidence"]
    C04 --> C06["C06 Review & Edit"]
    C05 --> C06
    C06 --> C07["C07 Privacy & Consent"]
    C07 --> C08["C08 Processing"]
    C08 --> C09["C09 Confirmation"]
    C09 --> C11["C11 Tracking & Timeline"]
    C02 --> C10["C10 My Grievances"]
    C02 --> C15["C15 Notification Inbox"]
    C02 --> C16["C16 Profile & Preferences"]
    C10 --> C11
    C15 --> C11
    C11 -->|"NEEDS_INFORMATION"| C12["C12 Additional Info"]
    C12 --> C11
    C11 -->|"RESOLVED"| C13["C13 Resolution & Feedback"]
    C13 -->|"Confirm"| C11
    C13 -->|"Dispute"| C14["C14 Dispute & Reopen"]
    C14 --> C11
```

```mermaid
stateDiagram-v2
    [*] --> RECEIVED: Citizen confirms & consents (C07-C09)
    RECEIVED --> TRIAGE_AND_ASSIGNMENT: Policy & department routing
    TRIAGE_AND_ASSIGNMENT --> IN_PROGRESS: Officer assigned
    IN_PROGRESS --> NEEDS_INFORMATION: Officer clarification request
    NEEDS_INFORMATION --> IN_PROGRESS: Citizen submits info (C12)
    IN_PROGRESS --> RESOLVED: Officer marks resolved (human review required if sensitive)
    RESOLVED --> CLOSED: Citizen confirms resolution (C13)
    RESOLVED --> REOPENED_FOR_REVIEW: Citizen disputes resolution (C14)
    REOPENED_FOR_REVIEW --> IN_PROGRESS: Supervisor reassigns/reviews
```

---

## 3. Conversation Logic, Sensitive Rules & Error Recovery

- **Stateful Progressive Extraction (`intakeEngine.ts`):** Every turn updates `original_complaint` (append-only citizen text) and infers `complaint_title`, `selected_category_id`, `responsible_department_id`, `location_details`, and `incident_date` without overwriting any field present in `citizen_edits`. Only one missing-field clarification question is asked per turn.
- **Sensitive Categories (`C010`, `C017`, `C018`, `C026`, `C030`):** Derived exclusively from `CATEGORY_MASTER`. Immediately displays `SensitiveNoticeBanner`, marks `identity_hiding = true` and `auto_resolution_allowed = false`, shields exact locality in summary cards, and requires human review.
- **Error & Degraded Paths:**
  - *GPS denied / unavailable:* Transitions `gpsStatus` to `'denied'` or `'unavailable'` without fabricating coordinates; taluka/locality manual entry remains fully usable.
  - *Browser lacks Web Speech API:* Falls back cleanly to an editable sample Marathi/Hindi/English transcript trigger (`Sample voice transcript`) so voice-to-correction UX works across all browsers.
  - *Unsupported file or >10 MB upload:* Rejected inline in `AttachmentPicker` with accessible `role="alert"`.
  - *Refresh recovery:* Unsent drafts persist in `localStorage` labelled `LOCAL_DRAFT / NOT_SUBMITTED`; demo grievances, notifications, and accessibility settings persist locally across reload.

---

## 4. Open Authentication Decision Boundary (`DEC-032`)

Citizen sign-in method remains intentionally undecided. `CitizenPortal` isolates this boundary behind `CitizenPreferences.authFlowCandidate`:
1. `SIGN_IN_BEFORE_INTAKE`: Future Supabase Auth gate wraps entry before `C04`.
2. `INTAKE_FIRST_AUTH_BEFORE_SUBMIT`: Citizen drafts in `C04`–`C06` using local draft persistence and authenticates cleanly before `C07`/`C08` submission.

---

## 5. Reference Reuse Matrix

| Reference Repository | Original Source File | Reusable Implementation | How Adapted for HackFusion | Destination in HackFusion | Attribution & Permission Notes |
|---|---|---|---|---|---|
| **Claude-Office** | `src/officeReducer.ts` | Pure `(state, action) -> { state, effects }` reducer decoupling transitions from side effects | Adapted into `reduceCitizenPortal` + `flushCitizenEffects` so persistence executes cleanly outside React StrictMode renders | `frontend/src/stores/citizenReducer.ts` | MIT (`Copyright (c) 2026 W17ANT`); zero third-party *The Office* assets/quotes used (`NOTICE.md` respected). |
| **Claude-Office** | `src/i18n.ts` | `useSyncExternalStore` locale subscription, `localStorage` persistence, `document.documentElement.lang` sync | Rewritten in TypeScript for `en`, `hi`, and `mr` (`LOCALE_DICTIONARIES`) without Node server dependency | `frontend/src/services/i18n.ts`, `locales.ts` | MIT (`Claude-Office`); clean civic Marathi/Hindi/English copy authored for HackFusion. |
| **Claude-Office** | `src/permissions.ts`, `PermissionCard.tsx` | Guarded approval transition checks and disabled-until-confirmed UX state | Adapted into explicit Consent (`C07`) and Resolution/Dispute (`C13`/`C14`) review gates | `IntakeReviewFlowScreens.tsx`, `PostSubmissionScreens.tsx` | MIT (`Claude-Office`); stripped terminal/HMAC coupling. |
| **Agent Flow** | `web/lib/timeline-models.ts`, `timeline-panel.tsx` | Chronological status/activity entry modeling and semantic status color mapping | Adapted into `StatusTimelineEvent` + `LifecycleStepper` + `StatusPill` on `C11` | `components/StatusPill.tsx`, `LifecycleStepper.tsx`, `PostSubmissionScreens.tsx` | Apache-2.0 (`Copyright 2025 Simon Patole`); zero Agent Flow branding/logos (`TRADEMARK.md` respected). |
| **FixMyStreet** | `Report/New.pm`, `councils_text_private.html`, `fill_in_details_form.html` | Progressive draft (`LOCAL_DRAFT`), privacy/non-public disclosure notice, optional photo handling | Adapted into conversational-plus-review flow (`C04`–`C07`) and `SensitiveNoticeBanner` | `AttachmentPicker.tsx`, `SensitiveNoticeBanner.tsx`, `IntakeReviewFlowScreens.tsx` | Reused within owner-confirmed scope (`AGPL-3.0+` notice preserved; clean React/TS implementation). |
| **FixMyStreet** | `WorkingDays.pm`, `Report/Update.pm` | Working-day deadline calculation skipping weekends & citizen-only reopen request workflow | Adapted `computeTargetSlaDate` (Mon–Fri preview) and separate `RESOLVED -> CLOSED` vs `REOPENED_FOR_REVIEW` (`C13`/`C14`) | `services/mockCitizenAdapter.ts`, `citizenReducer.ts` | Clean TypeScript adaptation aligned with HackFusion `DEC-024` and `DEC-027`. |
| **Sahana Eden** | `s3db/org.py`, `s3db/irs.py`, `s3db/req.py` | Department-category routing, separate alert vs curated incident entities, draft->submit->review preconditions | Enforced authoritative department lookup in `categoryMaster.ts`, non-merging `similar_case_note`, and review workflow gates | `services/categoryMaster.ts`, `PostSubmissionScreens.tsx` | MIT (`Copyright 2009-2026 Sahana Software Foundation`). |
| **HackFusion** | `frontend/src/App.tsx` (M0), `data/source/*.csv`, Stage 4–6 docs | Existing `/api/v1/health` monitor, exact 30 categories / 20 departments / 16 talukas, Tailwind v4 theme | Preserved M0 health panel as `DevStatusPanel` inside `CitizenPortal`; verified CSVs remain unchanged | `components/DevStatusPanel.tsx`, `services/categoryMaster.ts` | Existing HackFusion workspace codebase. |

---

## 6. Component Hierarchy, State & Mock Boundaries

- **Top Shell:** `App.tsx` -> `CitizenPortal.tsx` -> `PortalLayout.tsx` + screen view (`C01`–`C16` or `DevStatusPanel`).
- **Mock-to-API Swap Boundary:** All prototype persistence (`localStorage`), synthetic demo records (`INITIAL_DEMO_GRIEVANCES`, `INITIAL_DEMO_NOTIFICATIONS`), and deterministic multilingual extraction (`intakeEngine.ts`) are isolated under `frontend/src/services/`. Replacing them with FastAPI `/api/v1` endpoints + Supabase Auth tokens requires zero UI rewrite across `C01`–`C16`.
