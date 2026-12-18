# LokSuno — Complete Frontend Page Count & Visible UI Element Inventory

**Branch:** `integration-loksuno-consolidation`  
**Source Inspected:** `Project/hackfusion-grievance-platform/frontend/src/` (`App.tsx`, `layouts/`, `components/`, `features/`, `i18n/locales/en.json`)

---

## 1. Executive Page Count Summary

| Category | URL Routes (`App.tsx`) | Distinct Navigable Screens / Modes | Notes |
|---|---:|---:|---|
| **Public & Authentication Pages** | 8 | 8 | `/` (Landing), `/services`, `/services/:slug`, `/track`, `/login`, `/register`, `/auth/confirm`, `/forgot-password` |
| **Policies & Support Pages** | 4 | 4 | `/help`, `/policies/privacy`, `/policies/terms`, `/accessibility` |
| **Citizen Standalone Routes** | 5 | 4 | `/assistant`, `/assistant/voice`, `/citizen/map`, `/citizen/settings` (alias `/citizen/privacy`) |
| **Citizen Portal Internal Views (`/`)** | *(via `/`)* | 5 | `dashboard`, `new_grievance`, `my_grievances`, `grievance_detail`, `profile` |
| **Officer Portal Pages** | 14 | 13 | `/officer`, `/officer/priority` (alias `/officer/sla`), `/officer/workload`, `/officer/calendar`, `/officer/performance`, `/officer/pivot`, `/officer/scorecards`, `/officer/trends`, `/officer/corrections`, `/officer/audit`, `/officer/map`, `/officer/profile`, `/officer/settings` |
| **Admin Pages** | 2 | 2 | `/admin/login`, `/admin` |
| **Total Routed & Portal Screens** | **33 URL paths** | **36 navigable screens** | 31 distinct routed views + 5 internal Citizen Portal views |
| **Embedded & Standalone Feature Panels** | — | **19 panels** | Shared/embedded components and standalone Developer B operational modules |

---

## 2. Shared Layout Chrome (Visible Across Multiple Pages)

### 2.1 `PublicLayout` (Top Header + Footer)
Used by all Public, Auth, Policy/Support pages, and unauthenticated `/` landing page.
- **Header (`<header>`, sticky top):**
  - Mobile menu toggle button (`aria-label`: `Toggle public navigation`, hamburger icon) — opens mobile drawer.
  - Brand link (`/`): `LokSunoLogo` (emblem + `LokSuno` + optional `Citizen Grievance Portal`).
  - Desktop primary nav (`aria-label`: `Public navigation`):
    - `Home` (`/`)
    - `Services` (`/services`)
    - `Track Request` (`/track`)
    - `Help` (`/help`)
  - Right utility controls:
    - `EmergencyCallButton`: `Call 112` (`tel:112` link)
    - `LanguageSelector`: `Language` label + `<select>` (`Portal languages (native)`: English, हिन्दी, मराठी; `More Indian languages (Google Translate)`)
    - `AccessibilityDialog` trigger button: `Accessibility` (`aria-label`: `Open accessibility display settings`) → opens modal dialog (`Accessibility preferences`, Text size `Small`/`Normal`/`Large`, `High contrast mode` checkbox, Motion `Follow system setting`/`Always reduce motion`/`Allow standard motion`, `Reset to defaults` button, `Close` button)
    - Optional auth actions (`showAuthActions` true on public/policy pages, false on auth-only pages): `Sign in` (`/login`), `Create account` (`/register`)
  - Mobile drawer (`aria-label`: `Mobile public navigation`, when open): `Home`, `Services`, `Track Request`, `Help`, plus `Sign in` & `Create account` (if `showAuthActions`).
- **Footer (`<footer>`):**
  - Brand mark: `LokSuno`
  - Footer nav (`aria-label`: `Footer navigation`): `Services` (`/services`), `Track Request` (`/track`), `Help` (`/help`), `Privacy` (`/policies/privacy`), `Terms` (`/policies/terms`), `Accessibility` (`/accessibility`)
  - Language note: `Citizen grievance redressal · English · हिन्दी · मराठी`

### 2.2 `WorkspaceShell` (Authenticated Header + Persistent Sidebar + Mobile Drawer)
Used by `PortalLayout` (Citizen Portal, Citizen Assistant, Citizen Map, Citizen Settings), all 13 Officer Portal pages, and `AdminDashboardPage`.
- **Sticky Top Bar (`<header>`):**
  - Mobile sidebar toggle button (`aria-label`: `Toggle workspace navigation`)
  - Brand link (`/`): `LokSunoLogo`
  - Right utility cluster:
    - `EmergencyCallButton` (`Call 112`) — shown when `showEmergencyCall=true` (Citizen & Officer portals; hidden in Admin)
    - `LanguageSelector` — shown when `showUtilities=true` (Citizen & Officer; hidden in Admin)
    - `AccessibilityDialog` (`Accessibility` button) — shown when `showUtilities=true`
    - User initials pill badge (`userLabel` initials + label) — shown when `userLabel` is provided
- **Desktop Sidebar (`<aside>`, `w-62`, `#103D2B` dark civic green):**
  - Workspace eyebrow label (`CITIZEN WORKSPACE`, `OFFICER WORKSPACE`, or `ADMIN WORKSPACE`)
  - Primary navigation links/buttons (`navItems`)
  - Secondary navigation group (`extraNavItems`, separated by divider when present)
  - Bottom utility links: `Help & Support` (`/help`), `Sign out` / `Sign Out` button (`onSignOut`)
- **Mobile Slide-Over Drawer (when open):**
  - `Close` button, `navItems`, `extraNavItems`, `Help & Support`, `Sign out`
- **Main Content Header & Banners (`<main id="main-content">`):**
  - `Skip to main content` link (`#main-content`, focus-visible)
  - Screen-reader route announcement live region
  - Optional `bannerContent` (e.g., language save error alert, Google Translate active/unavailable status bar, officer auth notice)
  - Optional `breadcrumb`, `h1` (`title`), `subtitle`, `headerAction` slot

---

## 3. Master Page Index

| # | Route / View ID | Page Name | Layout Chrome |
|---:|---|---|---|
| 1 | `/` (unauthenticated) | Public Landing & Citizen Sign-In | `PublicLayout` |
| 2 | `/services` | Services Directory | `PublicLayout` |
| 3 | `/services/:slug` | Service Category Detail | `PublicLayout` |
| 4 | `/track` | Public Grievance Lookup | `PublicLayout` |
| 5 | `/login` | Citizen Sign In | `PublicLayout` |
| 6 | `/register` | Citizen Registration | `PublicLayout` |
| 7 | `/auth/confirm` | Email Confirmation | `PublicLayout` |
| 8 | `/forgot-password` | Password Reset | `PublicLayout` |
| 9 | `/help` | Help & Support | `PublicLayout` |
| 10 | `/policies/privacy` | Privacy & DPDP Policy | `PublicLayout` |
| 11 | `/policies/terms` | Terms of Use | `PublicLayout` |
| 12 | `/accessibility` | Accessibility Statement | `PublicLayout` |
| 13 | `/` (`dashboard`) | Citizen Dashboard | `WorkspaceShell` (`PortalLayout`) |
| 14 | `/` (`new_grievance`) | New Grievance Form | `WorkspaceShell` (`PortalLayout`) |
| 15 | `/` (`my_grievances`) | My Grievances List | `WorkspaceShell` (`PortalLayout`) |
| 16 | `/` (`grievance_detail`) | Citizen Grievance Detail | `WorkspaceShell` (`PortalLayout`) |
| 17 | `/` (`profile`) | Citizen Profile & First-Time Setup | `WorkspaceShell` (`PortalLayout`) |
| 18 | `/assistant` | LokSuno AI Assistant (Text Mode) | `WorkspaceShell` |
| 19 | `/assistant/voice` | LokSuno AI Assistant (Voice Mode) | `WorkspaceShell` |
| 20 | `/citizen/map` | Citizen Map | `WorkspaceShell` |
| 21 | `/citizen/settings` (`/citizen/privacy`) | Citizen Settings & Privacy Preferences | `WorkspaceShell` |
| 22 | `/officer` | Officer Department Work Queue | `WorkspaceShell` |
| 23 | `/officer/priority` (`/officer/sla`) | Officer Priority & SLA Queue | `WorkspaceShell` |
| 24 | `/officer/workload` | Officer Workload Distribution | `WorkspaceShell` |
| 25 | `/officer/calendar` | Officer Workload Calendar | `WorkspaceShell` |
| 26 | `/officer/performance` | Department Performance Comparison | `WorkspaceShell` |
| 27 | `/officer/pivot` | Interactive Pivot Reports & Drill-down | `WorkspaceShell` |
| 28 | `/officer/scorecards` | Department Scorecards | `WorkspaceShell` |
| 29 | `/officer/trends` | Historical Trend Analysis | `WorkspaceShell` |
| 30 | `/officer/corrections` | Citizen Correction Requests Queue | `WorkspaceShell` |
| 31 | `/officer/audit` | Before/After Audit Comparison | `WorkspaceShell` |
| 32 | `/officer/map` | Officer Map & Temporal Geo Operations | `WorkspaceShell` |
| 33 | `/officer/profile` | Officer Profile | `WorkspaceShell` |
| 34 | `/officer/settings` | Officer Settings & Preferences | `WorkspaceShell` |
| 35 | `/admin/login` | Admin Login | Standalone centered card |
| 36 | `/admin` | Admin User & Officer Management | `WorkspaceShell` |

---

## 4. Detailed Page-by-Page Visible UI Elements

### A. Public & Authentication Pages

#### 1. Public Landing & Citizen Sign-In (`/`, unauthenticated)
- **Layout:** `PublicLayout` (`showAuthActions=false`) + `Skip to main content` link.
- **Hero & Auth Split Section:**
  - Left column:
    - Pill badge: `A clearer way to resolve civic issues`
    - `h2`: `Your voice. Better public services.`
    - Description paragraph: `Report local problems, track progress, and stay informed as your grievance moves through the right department.`
    - Action row: `Report a problem` button (focuses email input), `Track a request` link (`/track`), `EmergencyCallButton` (`Call 112`)
    - Emergency disclaimer text: `Emergency calling opens your phone dialler directly. It does not use the AI assistant.`
  - Right column (`authCard`):
    - `LokSunoLogo` + `Citizen Grievance Portal`
    - **Default state:** Intro (`We'll send a secure sign-in link to your email. No password needed.`), optional missing-config/error alert, `Email address *` input (`you@example.com`), `Send Login Link` submit button (`Sending login link...` while busy)
    - **Callback verifying state:** `Completing sign-in...`, `Verifying your sign-in link and restoring your citizen session.`
    - **Check-email state:** `Check your email`, prompt with masked email, `Resend link in {seconds}s` / `Resend login link` button, `Use a different email` button
- **Service Categories Section (`What can we help with?`):**
  - `h2`: `What can we help with?` + subtitle + `View all services →` link (`/services`)
  - 5 featured service cards (links to `/services/{slug}`), each with `h3` title and description
- **How LokSuno Works Section (`How LokSuno works`):**
  - `h2`: `How LokSuno works`
  - 4-step grid: `1 Report`, `2 Review`, `3 Track`, `4 Respond`
- **Assistant & Lookup Split Section:**
  - Card 1: `Meet the LokSuno assistant` (`h2`), description, `Sign in to start` button
  - Card 2: `Public grievance lookup` (`h2`), description, `Track a request →` link (`/track`)

#### 2. Services Directory (`/services`)
- **Layout:** `PublicLayout` (`showAuthActions=true`)
- **Header:** `h1`: `Civic Services Directory`, subtitle, `← Back to home` link (`/`)
- **Search & Grid:**
  - Search input (`Search service categories...`)
  - Category cards grid (each linking to `/services/{slug}`): category title (`h2`), department badge, SLA days badge, description, `View details →` link
  - Empty search state when no categories match

#### 3. Service Category Detail (`/services/:slug`)
- **Layout:** `PublicLayout` (`showAuthActions=true`)
- **Breadcrumb / Back link:** `← All services` (`/services`)
- **Detail Card:** Category `h1` title, department & SLA badge, description, example issues list, `Report this issue` CTA link (`/login` or `/`), `Track existing request` link (`/track`), `EmergencyCallButton` (`Call 112`)
- **Not Found State (invalid slug):** `ErrorStateCard` (404) with `Browse all services` action

#### 4. Public Grievance Lookup (`/track`)
- **Layout:** `PublicLayout` (`showAuthActions=true`)
- **Header:** `h1`: `Public Grievance Lookup`, subtitle explaining privacy-safe public status lookup
- **Lookup Form:**
  - `Tracking reference` input (`e.g. LS-2026-0001`)
  - `Check Status` submit button
  - Quick example / validation error alert
- **Result Card (when found):**
  - Tracking ref badge, `StatusPill`, category, department, jurisdiction/broad locality, submitted date, updated date, public-safe status timeline/milestone summary, `Sign in for full details` link (`/login`)
- **Empty / Not Found State:** Message explaining no matching public record was found

#### 5. Citizen Sign In (`/login`)
- **Layout:** `PublicLayout` (`showAuthActions=false`)
- **Centered Auth Card:** Renders `CitizenAuthPanel` with `compactAuthOnly=true` (`Email address *` input, `Send Login Link` button, check-email/resend state, callback verification state)

#### 6. Citizen Registration (`/register`)
- **Layout:** `PublicLayout` (`showAuthActions=false`)
- **Card:** `h1`: `Create a Citizen Account`, passwordless/Magic Link onboarding explanation, `Email address *` input, `Send Registration Link` button, `Already have an account? Sign in` link (`/login`)

#### 7. Email Confirmation (`/auth/confirm`)
- **Layout:** `PublicLayout` (`showAuthActions=false`)
- **Status Card:** `h1` verification heading (`Confirming your email...` / `Email confirmed` / `Confirmation link invalid or expired`), status description, `Continue to LokSuno` link (`/`) or `Request a new sign-in link` link (`/login`)

#### 8. Password Reset (`/forgot-password`)
- **Layout:** `PublicLayout` (`showAuthActions=false`)
- **Card:** `h1`: `Reset Password / Account Recovery`, explanation note (citizens use Magic Link; staff/admin recovery instructions), `Email address` input, `Send Recovery Link` button, `Back to Sign In` link (`/login`)

---

### B. Policies & Support Pages

#### 9. Help & Support (`/help`)
- **Layout:** `PublicLayout` (`showAuthActions=true`)
- **Content:** `h1`: `Help & Support`, emergency `Call 112` card (`EmergencyCallButton`), FAQ accordion/sections (how to submit, tracking, evidence uploads, privacy), links to `/track`, `/services`, `/policies/privacy`, `/policies/terms`, `/accessibility`

#### 10. Privacy & DPDP Policy (`/policies/privacy`)
- **Layout:** `PublicLayout` (`showAuthActions=true`)
- **Content:** `h1`: `Privacy & DPDP Policy`, data minimization, consent, anonymisation, k=5 spatial privacy threshold, retention policy sections, `Back to home` link

#### 11. Terms of Use (`/policies/terms`)
- **Layout:** `PublicLayout` (`showAuthActions=true`)
- **Content:** `h1`: `Terms of Use`, citizen & staff acceptable use, grievance submission accuracy, SLA disclaimers, `Back to home` link

#### 12. Accessibility Statement (`/accessibility`)
- **Layout:** `PublicLayout` (`showAuthActions=true`)
- **Content:** `h1`: `Accessibility Statement`, WCAG 2.1 AA commitment, keyboard navigation, screen reader support, embedded `AccessibilitySettingsPanel` (Text size, High contrast, Motion preferences, Reset to defaults)

---

### C. Citizen Portal Internal Views (`/` when authenticated)

**Shared Citizen Sidebar (`PortalLayout` → `WorkspaceShell`):**
- Workspace label: `CITIZEN WORKSPACE`
- Primary nav (`navItems`): `Dashboard`, `New Grievance`, `My Grievances`, `Profile`
- Secondary nav (`extraNavItems`): `AI Assistant` (`/assistant`), `Map View` (`/citizen/map`), `Settings` (`/citizen/settings`)
- Bottom links: `Help & Support` (`/help`), `Sign Out` button
- Top header: `Call 112`, `LanguageSelector`, `Accessibility` button, user initials badge

#### 13. Citizen Dashboard (`/` → `dashboard`)
- **Page Header:** `h1`: `Welcome, {name}` (or `Citizen`), subtitle, `+ Raise Grievance` primary button (`onRaiseGrievance`)
- **Error Banner (if any):** Red alert with `Retry` button
- **4 Summary KPI Cards:** `Total Grievances`, `Under Review`, `In Progress`, `Resolved`
- **Offline Draft Banner (conditional, `OfflineDraftBanner`):** `Local draft · Not submitted` badge, `You have an unsent grievance draft on this device` (`h2`), draft title/saved time, `Resume Draft` button, `Discard Draft` button
- **Recent Grievances Section:**
  - Header: `Recent Grievances` (`h2`), `View all` button (when items > 0)
  - Receipt error alert (if PDF download fails)
  - Loading state (`Loading grievances...`), Empty state (`No grievances submitted yet` + `Create your first grievance` button), or List (up to 5 items):
    - Each row: `tracking_ref` monospace badge, `StatusPill`, grievance `title`, `category · department · Submitted {date}`, `Download PDF Receipt` compact button (`ReceiptDownloadButton`), `View details` button

#### 14. New Grievance Form (`/` → `new_grievance`)
- **Card Header:** `h1`: `Raise a New Grievance`, subtitle
- **Offline Draft Resume Banner (conditional):** `Resume your unsent local draft?`, `Resume Draft` button, `Discard Draft` button
- **Loading / Catalog Error State:** `Loading categories and jurisdictions...` or error alert + `Retry` button
- **Form Fields & Controls:**
  - Validation error alert (`role="alert"`)
  - `Complaint title *` text input (max 200)
  - `Category *` `<select>` + `Subcategory *` `<select>` (disabled until category chosen)
  - **Derived Policy Box (when subcategory selected):** `Responsible department`, `Default priority`, `Target SLA` (`{days} working days`), optional `Sensitive case` amber notice
  - `Description *` `<textarea>` (4 rows, max 5000)
  - `Taluka / Jurisdiction *` `<select>` + `Locality / Area *` text input (max 200)
  - **`LocationPicker` (Optional GPS & Map):**
    - `Incident Location Pin (Optional GPS)` heading
    - Address search: `Address, street, or landmark` input, `Search address` button, matching results list (`Select on map`, `Use in Locality / Area`)
    - GPS buttons: `Use my current location`, `Continue with manual area selection`
    - Consent prompt (when triggered): `Location Permission & Consent`, `Allow & detect location`, `Cancel — use manual area instead`
    - Map preview (`LocationMapPicker` with `MapLayerControl`), `Location confirmed` / `Pin awaiting confirmation` badge, WGS84 coordinates, accuracy note, `Confirm grievance location` button, `Find nearby address` button, `Reset pin to GPS reading`, `Re-detect GPS`, `Remove pin & use manual area`
  - **`EvidenceAttachmentSection` (staging mode):** File dropzone/input, validation alert, staged file list with progress bars and remove buttons
  - **Routing Confirmation Checkbox (when subcategory selected):** `I confirm routing this grievance under {category} to {department}`
  - **Local Draft Status Bar:** `Stored only in this browser...` / `Saving locally...` / `Saved locally at {time}` + `Discard Draft` button
  - **Form Footer Buttons:** `Cancel` button, `Submit Grievance` submit button (`Submitting...` while busy)

#### 15. My Grievances List (`/` → `my_grievances`)
- **Page Header:** `h1`: `My Grievances`, subtitle, `Search by radius / area` toggle button (`aria-expanded`), `New Grievance` primary button
- **Collapsible `RadiusSearchPanel` (when toggled open):**
  - Mode tabs (`Spatial search mode`): `Radius search` | `Draw area (Polygon / Rectangle)`
  - Interactive map (`LocationMapPicker`), `Use my current location` button, radius selector (`500 m`, `1 km`, `2 km`, `5 km`, etc.), `Search within radius` / `Clear / Reset` buttons; OR `Draw polygon` / `Draw rectangle` / `Finish editing` / `Edit selection` / `Clear selection` / `Search this area` buttons
  - Results list with distance/date & `Open details` buttons + `Previous` / `Page X of Y` / `Next` pagination
- **Filter Tablist:** `All`, `Under Review`, `In Progress`, `Resolved`, `Closed`
- **Error Alert (if any):** Message + `Retry` button
- **Grievances List Panel:**
  - Loading / Empty state (`No grievances yet` or `No grievances in this status`)
  - Each item: `tracking_ref`, `StatusPill`, `title`, `category · Submitted {date} · Updated {date}`, `Download PDF Receipt` compact button, `Open details` button

#### 16. Citizen Grievance Detail (`/` → `grievance_detail`)
- **Top Action Bar:** `← Back to My Grievances` button, `Download PDF Receipt` button (`ReceiptDownloadButton`)
- **Just-Submitted Banner (conditional):** Green confirmation banner with tracking reference
- **Loading / Error State:** Loading text or error alert + `Retry` button
- **Main Detail Card:**
  - `tracking_ref` badge, `StatusPill`, `Priority` pill, `Sensitive case` badge (if sensitive), `h1` grievance title
  - Metadata grid: `Category`, `Subcategory`, `Responsible department`, `Taluka / Jurisdiction`, `Locality / Area`, `Submitted`, `Last updated`, `Target SLA`
  - `Description` section + confirmed GPS coordinates (if attached)
- **Embedded Child Sections (in order):**
  1. `EvidenceAttachmentSection` (upload mode: existing attachments list, download/preview links, upload additional evidence)
  2. `CitizenActivityTimeline` (`Activity timeline` heading, chronological events with actor/status/notes)
  3. `GrievanceCommunicationThread` (`Citizen–Department communication` `h2`, unread count badge, message list with `Mark as read` / `Load {count} more messages`, `Message type` select `Reply`/`Clarification`, `Your message to the department` textarea + `{count} / 2000`, `Send Message` button)
  4. `ResolutionFeedbackDisputePanel` (`Resolution feedback and dispute` `h2`, eligibility notice or 1–5 star rating buttons, resolved/unresolved radio group, `Written feedback` textarea, `Submit Feedback` button; `Dispute this resolution` toggle + `Dispute reason` & `Supporting explanation` form + `Submit Dispute Request` button; dispute review status history)
  5. `CitizenCorrectionSection` (`Complaint correction history` `h2`, `Request correction` / `Close form` button, original vs current accepted values comparison, correction request form with `Field to correct` select, `Proposed new value`, `Reason for correction`, `Submit correction request`, history list with `Cancel pending request` button)

#### 17. Citizen Profile & First-Time Setup (`/` → `profile`)
- **Profile Form Card:**
  - `h1`: `Complete your profile` (first-time) or `Your Profile`
  - Subtitle + error/success alerts
  - `Email address` read-only input + hint
  - `Full name *` text input
  - `Preferred language *` `<select>` (English, हिन्दी, मराठी)
  - Role notice banner (`Citizen account...`)
  - Submit button: `Save & Continue` (first-time) or `Save Changes`
- **Accessibility Preferences Card:** `Accessibility preferences` (`h2`) + `AccessibilitySettingsPanel` (`Text size` Small/Normal/Large, `High contrast mode` checkbox, `Motion and animations` radios, `Reset to defaults` button)
- **Privacy & Consent Card (hidden on first-time setup):** `ConsentPreferencesPanel` (`Privacy & Consent Records` `h2`, `Retry` button, list of consent purposes with `Granted`/`Revoked`/`Not granted` badge, policy version, `Grant consent` / `Revoke consent` buttons)

---

### D. Citizen Standalone Routes

#### 18 & 19. LokSuno AI Assistant (`/assistant` & `/assistant/voice`)
- **Layout:** `WorkspaceShell` (`CITIZEN WORKSPACE`, sidebar: `Dashboard`, `New Grievance`, `My Grievances`, `AI Assistant`, `Map View`, `Settings`; `Call 112`, `LanguageSelector`, `Accessibility`)
- **Main Content:**
  - `h1`: `LokSuno Assistant`, mode indicator (`Text` vs `Voice` mode when `/assistant/voice`)
  - Pending AI notice (`AI backend orchestration is not yet connected in this environment.`) + `HumanSupportQueueCard` (`Human Support & Callback` + `Open Standard Grievance Form` button)
  - Chat / prompt input (`Type your issue here, or use the Standard Grievance Form...`), voice toggle/mic button (in voice mode), `Send` button
  - `Structured Draft Preview` (`h2`) card showing extracted title/category/locality/description preview
  - `Immediate Emergency` (`h2`) card with `EmergencyCallButton` (`Call 112`)

#### 20. Citizen Map (`/citizen/map`)
- **Layout:** `WorkspaceShell` (`CITIZEN WORKSPACE`, same citizen sidebar)
- **Main Content:**
  - `h1`: `Citizen Map`, privacy notice
  - Embedded `RadiusSearchPanel` (mode tabs `Radius search` / `Draw area`, interactive `LocationMapPicker` with `MapLayerControl`, radius/polygon controls, results list with `Open details`)

#### 21. Citizen Settings & Privacy Preferences (`/citizen/settings`, alias `/citizen/privacy`)
- **Layout:** `WorkspaceShell` (`CITIZEN WORKSPACE`, same citizen sidebar)
- **Main Content:**
  - `h1`: `Settings & Privacy Preferences`
  - Preferred Language card (`Preferred Language` select + save)
  - `AccessibilitySettingsPanel` card
  - `ConsentPreferencesPanel` card

---

### E. Officer Portal Pages (13 Distinct Views, 14 URL Routes)

**Shared Persistent Officer Sidebar (`officerNav.ts` → `WorkspaceShell`):**
- Workspace label: `OFFICER WORKSPACE`
- All 13 items **always visible** in the sidebar:
  1. `Work Queue` (`/officer`)
  2. `Priority & SLA Queue` (`/officer/priority`)
  3. `Workload` (`/officer/workload`)
  4. `Calendar` (`/officer/calendar`)
  5. `Performance` (`/officer/performance`)
  6. `Pivot Reports` (`/officer/pivot`)
  7. `Scorecards` (`/officer/scorecards`)
  8. `Trends` (`/officer/trends`)
  9. `Corrections` (`/officer/corrections`)
  10. `Audit Trail` (`/officer/audit`)
  11. `Map Operations` (`/officer/map`)
  12. `Profile` (`/officer/profile`)
  13. `Settings` (`/officer/settings`)
- Top header: `Call 112`, `LanguageSelector`, `Accessibility` button, user initials badge
- Bottom sidebar: `Help & Support` (`/help`), `Sign Out` button
- Top auth banner (when authenticated): `Sign in with your provisioned officer account. Active staff assignment in LokSuno is verified by the backend.`

#### 22. Officer Work Queue (`/officer`)
- **Page Header:** `h1`: `Department work queue`, scope summary (`Showing scoped records for {departments} ({roles}).`), `Reset filters` button
- **Filter & Sort Panel (`form`):**
  - `Search cases` input (`Reference ID, category, locality, or summary...`) + `Search` button
  - Selects: `Department`, `Status`, `Category`, `Subcategory`, `Taluka / jurisdiction`, `Assignment` (`All permitted cases` / `Assigned to me` / `Unassigned cases`), `Priority`
  - Date inputs: `Submitted from`, `Submitted to`
  - `Sort order` select (`Newest first`, `Oldest first`, `Recently updated`)
- **Queue List / States:**
  - Loading / Access Denied (`Department queue access restricted`) / Error (`Retry` button) / Empty (`No matching cases in your department queue`)
  - Case cards (`OfficerQueueCard`): tracking ref, `StatusPill`, priority badge, `Sensitive case` badge, title, category, department, jurisdiction, assignment badge (`Unassigned` / `Assigned to you` / `Assigned officer`), submitted/updated/SLA due dates, `Open case` button
  - Pagination: `Showing {start}–{end} of {total} cases`, `Previous`, `Next`
- **Case Preview Drawer/Panel (when `Open case` clicked):** `Authorized queue case summary` (`h2`), `Close` button, case metadata & O2/O3 workflow notice

#### 23. Officer Priority & SLA Queue (`/officer/priority`, alias `/officer/sla`)
- **Shared component with Work Queue (`priorityMode=true`):**
  - `h1`: `Priority work queue`, deterministic priority ordering subtitle (`Critical → High → Medium → Low`)
  - Priority summary filter chips (`All priority tiers`, `Critical (N)`, `High (N)`, `Medium (N)`, `Low (N)`, `Unspecified priority`)
  - SLA separation note (`Canonical priority and SLA due dates are tracked separately...`)
  - Priority-first sort options (`Priority (Critical first) · Oldest` / `Newest` / `Recently updated` / `Earliest SLA due`)
  - Grouped tier sections with `OfficerQueueCard` items, pagination, and case preview panel

#### 24. Officer Workload Distribution (`/officer/workload`)
- **Header:** `h1`: `Officer workload distribution`, subtitle, scope summary, `Reset filters` button
- **Filters:** `Department`, `Assigned officer (scoped)`, `Priority`, `Status`, `Taluka / jurisdiction`, `SLA state` (`All SLA states`, `Overdue active only`, `On track active`, `No SLA due date`), `Submitted from`, `Submitted to`, `Sort order` (`Highest workload`, `Lowest workload`, `Most critical cases`, `Most overdue cases`, `Officer label`)
- **Fairness Notice:** `Workload counts show current case volume only and are separate from officer performance scoring.`
- **6 Summary KPI Cards:** `Total authorized`, `Assigned`, `Unassigned`, `Active (non-terminal)`, `Resolved / Closed`, `Overdue (verified SLA)`
- **Officer Workload Comparison Table (`h2`):** Columns: `Officer`, `Department share` (`%`), `Total`, `Active`, `Critical`, `High`, `Medium`, `Low`, `Overdue` (or `No assigned officers in current view` empty state)
- **Breakdowns:** `Unassigned backlog summary` (`{count} active unassigned`, `{count} resolved/closed unassigned`), `Priority distribution`, `Canonical status breakdown`

#### 25. Officer Workload Calendar (`/officer/calendar`)
- **Header:** `h1`: `Officer Workload Calendar`, subtitle
- **Toolbar:**
  - View switcher: `Month` | `Week` | `Day`
  - Navigation: `Previous`, `Today`, `Next`, `Showing` active date window label
- **SLA Notice:** `Pending O5 working-day SLA engine. Unverified SLA deadlines are shown as unavailable.`
- **`CalendarFilters`:** `Department`, `Assigned officer (scoped)`, `Priority`, `Status`, `Taluka / jurisdiction`, `Assignment`, `Reset filters` button
- **6 Period Workload Indicator Cards (`h2`):** `Assigned in period`, `Unassigned`, `Critical & high`, `Upcoming deadlines`, `Overdue deadlines`, `Missing SLA`
- **Calendar Grid (`CalendarMonthView` / `CalendarWeekView` / `CalendarDayView`):** Day cells with event counts, `Overdue` badges, `CalendarEventCard` items (`SLA due` / `Submitted` tags, `Details` button)
- **Selected Event Drawer/Panel:** `Selected calendar event` (`h2`), `Close` button, event metadata (`Category`, `Status`, `Assignment`, `Verified SLA due`, `Department`, `Jurisdiction`)

#### 26. Department Performance Comparison (`/officer/performance`)
- **Header:** `h1`: `Department Performance Comparison`, subtitle, provenance badge (`Live operational data`), scope badge (`Supervisor cross-department scope` or `Single-department scoped view`), attribution notice
- **Filters (`Performance filters`):** `Department`, `Category`, `Taluka / jurisdiction`, `Focus metric`, `Submitted from`, `Submitted to`, `Sort departments by` (`Department name`, `Highest intake`, `Highest backlog`, `Highest resolution rate`, `Fastest median duration`), `Reset filters` button
- **6 Summary Cards (`Authorized department summary`):** `Total intake`, `Active backlog`, `Resolved & closed`, `Cohort resolution rate`, `Median duration`, `Unassigned cases`
- **SLA Compliance Card:** `Working-day SLA compliance (O5 pending)` with `Unavailable` badge
- **Charts (`Department comparison charts`):** `Intake (dark) vs active backlog (amber)`, `Cohort resolution rate & median duration`
- **Department Breakdown Table (`h2`):** Columns: `Department`, `Intake`, `Active backlog`, `Unassigned`, `Resolved / closed`, `Resolution rate`, `Median duration`, `Backlog priority`, `Queue` (`Open queue` link to `/officer`)
- **Category Distribution & Synthetic Baseline:** `Category distribution` (with `< 5 suppressed` privacy cells), `Synthetic historical baseline` (`Total records`, `Resolved / closed`, `Avg resolution days`), `Data quality & disclosure notices`

#### 27. Interactive Pivot Reports & Drill-down (`/officer/pivot`)
- **Header:** `h1`: `Interactive Pivot Reports & Drill-down`, subtitle
- **`PivotBuilderControls` (`Pivot configuration`):**
  - Dimension & measure selects: `Rows`, `Columns` (`None (flat summary)` option), `Measure`, `Aggregation`, `Data source` (`Live operational data` / `Synthetic historical baseline`)
  - Filter selects/inputs: `Department`, `Taluka / jurisdiction`, `Category`, `Priority`, `Status`, `Submitted from`, `Submitted to`, `Reset filters` button
- **`PivotMatrixTable` (`Pivot report matrix` `h2`):** Dynamic row/column headers, `Total` column, `< 5 suppressed` / `N/A` cells, clickable `View contributing cases` cells
- **`PivotDrilldownPanel` (when a drillable cell is selected):** `Drill-down records` (`h2`), privacy note, `Close` button, 7-column table (`Reference`, `Title`, `Department`, `Category`, `Priority`, `Status`, `Submitted`), `Previous` / `Next` pagination

#### 28. Department Scorecards (`/officer/scorecards`)
- **Header:** `h1`: `Department Scorecards`, subtitle, `noCompositeNote` disclaimer (`Scorecards report verified individual metrics only...`)
- **Filters (`Scorecard filters`):** `Department`, `Submitted from`, `Submitted to`, `Reset filters` button
- **Scorecard Cards:** Department heading, period label (`All observed periods` or date range), individual metric cards with `Numerator`, `Denominator`, value, and `Unavailable` badge where applicable; empty/error (`Retry`) states

#### 29. Historical Trend Analysis (`/officer/trends`)
- **Header:** `h1`: `Historical Trend Analysis`, subtitle
- **Filters (`Trend filters`):** `Time grain` (`Daily` / `Weekly` / `Monthly`), `Data source` (`Live operational data` / `Synthetic historical baseline`), `Department`, `Priority`, `Submitted from`, `Submitted to`, `Reset filters` button
- **SLA Fallback Notice:** `Pending O5 working-day SLA engine...`
- **Charts / Series:** `Observed period trends` (`Intake`, `Resolved/closed`, `Active backlog`), `Category intake breakdown` (with `< 5 suppressed` privacy cells)

#### 30. Citizen Correction Requests Queue (`/officer/corrections`)
- **Header:** `h1`: `Citizen Correction Requests`, subtitle, `P1 pending` notice
- **Queue List / Empty State (`No correction requests in your authorized scope.`):**
  - Each item: grievance ref, field name, original vs proposed value comparison, citizen reason, `Decision reason` input, `Approve & apply` button, `Reject` button

#### 31. Before/After Audit Comparison (`/officer/audit`)
- **Header:** `h1`: `Before/After Audit Comparison`, subtitle
- **Lookup Form:** `Grievance reference or ID` input (`e.g. LS-2026-0001`), `Inspect history` submit button
- **Provider Notice (when P1 unavailable):** `P1 immutable audit provider unavailable` + `Unavailable` badge
- **`AuditEventFilters`:** `Event type`, `Actor type`, `Changed field`, `Submitted from`, `Submitted to`, `Reset filters` button
- **`AuditEventList` (`Audit event timeline`):** Event cards with `Reason`, `Show changes` / `Hide changes` toggle button expanding `AuditFieldDiff` (`Before` / `(empty)` / `After` values), `Previous` / `Next` pagination

#### 32. Officer Map & Temporal Geo Operations (`/officer/map`)
- **Layout:** `WorkspaceShell` (`OFFICER WORKSPACE`, 13-item sidebar)
- **Header:** `h1`: `Officer Map Operations`, subtitle
- **Main Content (`TemporalGeoViewPanel`):**
  - `Time-based geographic distribution` (`h2`), provenance note (`{source} · Timezone: {timezone} · k=5 suppression`)
  - Filter bar: `Start date`, `End date`, `Time granularity` (`Daily` / `Weekly` / `Monthly`), `Data source` (`Live operational grievances` / `Synthetic demo history`), `Apply filters` button
  - Period stepping & comparison: `Previous period`, `Next period`, `Selected period` select, `Compare with period` select (`No comparison` option), comparison summary / k=5 suppression notice
  - Interactive choropleth map (`Time-based jurisdiction grievance choropleth map`), `Volume legend`, `< 5 (suppressed)` badges, `Jurisdictions without boundary geometry` list

#### 33 & 34. Officer Profile (`/officer/profile`) & Officer Settings (`/officer/settings`)
Both share `OfficerProfileSettingsPage` wrapped in `WorkspaceShell`, switched by `mode="profile"` vs `mode="settings"`:
- **When `mode="profile"` (`/officer/profile`):**
  - `h1`: `Officer Profile`
  - Officer Identity & Scope card: Full name, Email, Role (`Officer` / `Supervisor` / `Admin`), Assigned Department, Assigned Jurisdiction, Status badge (`Active`)
- **When `mode="settings"` (`/officer/settings`):**
  - `h1`: `Officer Settings & Preferences`
  - **4 Operational Settings Sections:**
    1. **Queue & Triage Defaults:** Default landing view select (`Work Queue` / `Priority & SLA Queue` / `Workload` / `Calendar`), Default sort order select (`Priority (Critical first)` / `Newest first` / `Earliest SLA due`), Cases per page select (`15` / `25` / `50`), Auto-refresh interval select (`Off` / `Every 2 minutes` / `Every 5 minutes`)
    2. **SLA & Escalation Alerts:** Checkboxes (`In-portal SLA warning alerts`, `Email digest for assigned cases`, `Notify on citizen replies`), `Escalation warning threshold` select (`24 hours` / `48 hours` / `72 hours` before SLA due)
    3. **Calendar & Shift Schedule:** `Default calendar view` select (`Month` / `Week` / `Day`), `Working hours` (`Start` & `End` time/selects), `Save Officer Preferences` button + saved confirmation banner
    4. **Display & Accessibility:** `LanguageSelector` + `AccessibilitySettingsPanel` (Text size, High contrast, Motion, Reset to defaults)

---

### F. Admin Pages (2 Routes)

#### 35. Admin Login (`/admin/login`)
- **Centered Card (no public navbar/footer):**
  - `LokSunoLogo`
  - `h1`: `Admin Login`, subtitle
  - Auth error alert (when login fails or non-admin account signs in)
  - `Email / Login ID` input (`greviance@gmail.com` placeholder)
  - `Password` input with `Show` / `Hide` password toggle button (`aria-label`)
  - `Login` submit button (`Signing in...` while busy)
  - `Back to Citizen Portal` link (`/`)

#### 36. Admin User & Officer Management (`/admin`)
- **Layout:** `WorkspaceShell` (`ADMIN WORKSPACE`, sidebar: `User & Officer Management` (`/admin`), `Officer Portal` (`/officer`), `Citizen Portal` (`/`), `Help & Support` (`/help`), `Sign out` button; `showEmergencyCall=false`, `showUtilities=false`)
- **Header:** `h1`: `User & Officer Management`, subtitle
- **3 Summary KPI Cards:** `Total Users`, `Officers`, `Active Officers`
- **Toolbar & Filters:**
  - Search input (`Search by name or email...`)
  - `+ Add Officer` primary button (opens modal)
  - 5 Filter Tabs: `All Users`, `Citizens`, `Officers`, `Active Officers`, `Inactive Officers`
  - 2 Dropdown Filters: `All Departments` `<select>`, `All Jurisdictions` `<select>`
- **Users & Officers Table (6 columns):** `Name`, `Email`, `Type` (`Citizen` / `Officer` badge), `Department`, `Area`, `Status` (`Active` / `Inactive` / `Pending` badge)
- **Pagination Bar:** `Showing X–Y of Z`, `Previous` button, `Next` button
- **`Appoint Officer` Modal (when `+ Add Officer` clicked):**
  - Modal heading `Appoint Officer`, `Close` button
  - Mode tabs: `Existing User` | `Invite by Email`
  - `Existing User` select dropdown OR `Email` + `Full Name` inputs
  - `Department *` `<select>`, `Jurisdiction *` `<select>`
  - Role notice (`Grants Officer role...`)
  - Footer buttons: `Cancel`, `Confirm Appointment`

---

## 5. Embedded & Standalone Feature Panels (19 Components)

These components are either embedded inside the routed pages above or exported in `frontend/src/features/*` and `frontend/src/components/*` for operational/supervisor/compliance workflows:

| # | Component (`src/...`) | Visible UI Elements |
|---:|---|---|
| 1 | `features/officer-dashboard/OfficerDashboardShell.tsx` | Eyebrow `Staff Operations`, `h1`: `Officer Workspace`, KPI cards (`Open assigned`, `SLA overdue`), scope badges, `Search assigned cases` input, `Filter by status` select (`Assigned`, `In Progress`, `Needs Clarification`, `Resolution Pending Review`), case list with `SLA due` & `Open case` buttons |
| 2 | `features/status-transitions/StatusTransitionPanel.tsx` | `Workflow status update` (`h2`), `Current status` badge, `Next status` select, `Reason code` input, `Citizen-safe progress note` textarea, `Update status` button |
| 3 | `features/assignments/AssignmentControlPanel.tsx` | `Officer assignment` (`h2`), O2 migration notice, `Select officer` select, `Assignment reason` input, `Assign officer` button |
| 4 | `features/bulk-assignment/BulkAssignmentPanel.tsx` | `Bulk grievance assignment` (`h2`), case selection checkboxes, `Assign batch to officer` select, `Batch assignment reason` input, `Preview eligibility` button, `Assign selected cases` button, preview/execution summary banners |
| 5 | `features/reassignment/ReassignmentPanel.tsx` | `Reassign case & handoff history` (`h2`), `Reassign to officer` select, `Reassignment reason` input, `Reassign case` button, `Assignment & handoff trail` (`h3`) with `Current` / `Unassigned` badges |
| 6 | `features/internal-notes/InternalOfficerNotesPanel.tsx` | `Internal officer notes` (`h2`), `Hidden from citizen` badge, `Note category` select (`Field investigation`, `Supervisor guidance`, `Escalation context`, `Shift handoff`), `Internal note` textarea, `Add internal note` button, staff-only notes list |
| 7 | `features/sla-monitoring/SlaBreakdownCard.tsx` | `SLA deadline engine` (`h2`), `SLA health` badge, `Resolution deadline`, `Calendar policy` (`24x7 exempt schedule` / `Working days schedule`), `Non-working days skipped`, `Critical 24x7 acknowledgment deadline` |
| 8 | `features/sla-escalation/SlaEscalationPanel.tsx` | `SLA escalation alerts` (`h2`), `Run escalation check` button, `Escalation tier` select (`All escalation tiers`, `Critical Ack Breach (L2)`, `Overdue SLA Breach (L2)`, `Approaching SLA Warning (L1)`), escalated grievances list |
| 9 | `features/supervisor-review/SupervisorReviewQueue.tsx` | Eyebrow `Supervisor Governance`, `h1`/`h2`: `Supervisor review & approval queue`, `Queue view` select (`Pending resolution sign-off`, `Reopened disputes`, `Overdue SLA escalations`, `All supervisor review items`), case list with `Review case` button, decision panel (`Decision rationale` textarea, `Approve resolution`, `Return to officer`, `Close case` buttons) |
| 10 | `features/evidence-derivatives/EvidenceDerivativeGallery.tsx` | `Sanitized Evidence & Safe Derivatives` (`h3`), `Close` button, `EXIF & GPS Stripped` & `Orientation Normalized` badges, thumbnail/private asset cards |
| 11 | `features/evidence-redaction/RedactionEditor.tsx` | `Visual Evidence Redaction` (`h3`), `Close` button, `Redaction Method` select (`Solid Black Mask`, `Gaussian Blur`, `Pixelate`), `Redaction Justification` input, `Redaction Regions` (`X`, `Y`, `W`, `H` inputs) + `Add Region` button, `Apply Redaction & Audit Event` button, `Redacted Output Preview` |
| 12 | `features/identity-anonymisation/AnonymisationInspector.tsx` | `Identity Anonymisation Inspector` (`h3`), `Close` button, `Category`, `Broad Locality`, `Pseudonym Reporter`, `Contact Hint`, `Withheld` / `Exact GPS Coordinates Withheld` / `Sensitive Case Identity Obfuscated` badges, `Redacted Fields` list |
| 13 | `features/event-replay/OperationalReplayStudio.tsx` | `Operational Replay Studio` (`h3`), `Close` button, `Reconstructed Historical State` (`h4`), `Timeline Scrubber` range input, `Event Execution Trace` (`h4`) |
| 14 | `features/notifications/NotificationOutboxMonitor.tsx` | `Transactional Notification Outbox` (`h3`), `Dispatch Outbox` & `Close` buttons, outbox table (`Recipient`, `Subject`, `Status`, `Retries`), delivery summary |
| 15 | `features/open311/Open311AdapterSandbox.tsx` | `Open311 GeoReport v2 Integration` (`h2`), `Available Services Catalog` (`h3`), `Submit GeoReport Request` form (`Service Code` select, `Description` textarea, `Address String`, `Latitude`, `Longitude`, `Submit Open311 Request` button), `Query Request Status` lookup (`311-...` input + `Lookup` button) |
| 16 | `features/access-hierarchy/AccessHierarchyMatrix.tsx` | `Role-Based Access Hierarchy` (`h3`), `Close` button, role permission counts & `Granted Capabilities`, `Live Access Token Evaluator` (`Permission Code` input + `Check Access` button) |
| 17 | `features/retention-policies/RetentionPolicyDashboard.tsx` | `Data Retention & Statutory Archival Dashboard` (`h3`), `Close` button, 4 KPI cards (`Active Schedules`, `Legal Holds`, `DPDP Compliance`, `Audit Trail`), `Statutory Retention Schedules` table (`Category`, `Retention`, `Action on Expiry`, `Legal Basis`), `Run Simulation / Execute Archival` (`Simulate (Dry-Run)` & `Execute Archival` buttons) |
| 18 | `components/FieldStaffCapturePanel.tsx` | `Offline field-staff capture` (`h2`), `Online`/`Offline · Queueing locally` badge, pending count, form (`Grievance title`, `Category`, `Jurisdiction`, `Locality`, `Field observation details`, `Capture current GPS`, evidence file input, `Save local draft`, `Mark ready to sync`), `Local capture outbox` (`Sync ready captures`, `Clear local queue` with confirm/cancel, conflict resolution `Keep server version` / `Overwrite with local`, `Edit`, `Retry sync`) |
| 19 | `components/DepartmentServiceAreaPanel.tsx` | `Department service-area coverage` (`h3`), `Department` select, `Jurisdiction filter` select, verification badge (`Verified coverage` / `Unverified synthetic uniform mapping` / `Coverage unavailable`), `Coverage provenance`, `Service-area legend` |
