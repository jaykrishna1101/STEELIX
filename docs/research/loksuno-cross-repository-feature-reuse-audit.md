# LokSuno — Cross-Repository Feature Reuse Audit

- **Date:** 2026-11-30
- **Scope:** Read-only cross-repository source-code audit comparing **LokSuno (Citizen Grievance Portal)** against four primary open-source platforms (`egovernments/Citizen-Complaint-Resolution-System`, `sahana/eden`, `ushahidi/platform`, `ushahidi/platform-client-mzima`) and three existing reference codebases (`FixMyStreet`, `agent-flow`, `Claude-Office`).
- **Boundary:** Research-only deliverable. No application code, database schema, migrations, configurations, or feature branches were modified. All claims are grounded in inspected source files and commit hashes.

---

## 1. Executive Recommendation

**Adopt a Hybrid Pattern-Extraction + Selective-Port Strategy anchored on DIGIT CCRS (`egovernments/Citizen-Complaint-Resolution-System`) for municipal multi-domain workflows & analytics, FixMyStreet for civic intake & privacy hardening, Sahana Eden for hierarchical GIS & governance, and `agent-flow` / `Claude-Office` for directly portable React 19 / TypeScript modules.**

1. **Best Overall Domain & Multi-Department Match — DIGIT CCRS (`Citizen-Complaint-Resolution-System`, MIT):**
   - CCRS is purpose-built for multi-department Indian municipal grievance redressal. Its MDMS-driven `ComplaintTemplateTypeConfig` + `ExtendedAttributesValidationService.java`, `EscalationService.java`, `EmployeeContextService.java`, and dynamic 3-grain `AnalyticsController` (`complaint_facts`, `complaint_events`, `complaint_open_state_daily`) map directly to LokSuno's `O1/O2/O5`, `O7/O8/O13/O15`, `V6–V9`, and multi-domain category/SLA requirements.
   - Because CCRS runs on Java 17 / Spring Boot 3.2.2 + React 17, **do not adopt its runtime stack**; instead, **port its domain schemas, 3-grain analytics query grammar, and escalation/MDMS patterns** into LokSuno's FastAPI + PostgreSQL/Supabase + React 19 stack under MIT license.
2. **Strongest Civic Intake, Spatial Privacy & SLA Math — FixMyStreet (AGPL-3.0) & Sahana Eden (MIT):**
   - Port FixMyStreet's **algorithms** (not Perl code, avoiding AGPL-3.0 copyleft contamination): `WorkingDays.pm` holiday/weekend SLA math, `ImageMagick.pm` EXIF stripping & bounding-box redaction (via Python `Pillow`), `fixture-postgis.sql` `ST_DWithin` duplicate deflection, and `offline_draft.js` IndexedDB recovery.
   - Port Sahana Eden's **MIT-licensed domain architectures**: `S3Audit` (`old_value`/`new_value` field diffing for `P1/P2/P9`), `S3Report`/`TimePlot`/`S3Summary` unified filter+pivot+map+chart architecture (`V6–V9`), `consent.py`/`anonymize.py` privacy controls, and `gis_location` L0–L5 PostGIS hierarchy (`G5/G9`).
3. **Avoid Direct Code Reuse from Ushahidi (`ushahidi/platform` & `platform-client-mzima`, AGPL-3.0):**
   - Ushahidi is a general-purpose crowdsourced survey/map collection engine (PHP/Laravel 8 + Angular 14/Ionic 7, AGPL-3.0). Aside from referencing `platform-client-mzima`'s `leaflet.markercluster` (`G6`) and Capacitor/Ionic offline queue pattern (`I7`), it lacks municipal department routing, SLAs, officer queues, audit diffs, and multi-grain analytics.
4. **Directly Portable TypeScript / React 19 Building Blocks (`agent-flow` Apache-2.0, `Claude-Office` MIT):**
   - Directly adapt `Claude-Office`'s `i18n.ts` + `hardcoded-strings.test.ts` (`C4`), `permissions.ts` (`O5/P2` optimistic locking), and `incident.ts` (`O13` threshold escalation), plus `agent-flow`'s `use-virtual-list.ts` (`O7/O13/P9`), `use-canvas-camera.ts`, `timeline-panel.tsx` (`G10/V7`), and `sanitize.ts`.

---

## 2. Repository Summaries (Verified Source & Commit Hashes)

| Repository | Inspected Commit (`HEAD`) | License | Primary Tech Stack | Core Domain |
| :--- | :--- | :--- | :--- | :--- |
| **egovernments/Citizen-Complaint-Resolution-System** | `0c8ca9f716f78e7347a522a6fb996865206306fc` | **MIT** (`LICENSE`) | Java 17, Spring Boot 3.2.2, PostgreSQL, Kafka, React 17, Leaflet 1.7.1, ApexCharts 3.45.2, `react-i18next` | Indian municipal Public Grievance Redressal (DIGIT PGR v3.0.0) |
| **sahana/eden** | `5cc0fe1d2cf7cc4d58c6939a6e8d085b7d3c00a9` | **MIT** (`LICENSE`) | Python, web2py / S3DAL, PostgreSQL + PostGIS, OpenLayers 2 / WIP OL6, D3 3.4.9 / NVD3 1.8.5 | Humanitarian emergency, incident, logistics & multi-agency GIS |
| **ushahidi/platform** | `908f242de8759faed6341c05ba8031293653008a` | **AGPL-3.0** (`LICENSE-AGPL`) | PHP >=7.4 <8, Laravel 8, Laravel Passport, MySQL/MariaDB | Crowdsourced crisis/civic survey & post API server |
| **ushahidi/platform-client-mzima** | `4dd80ccad16dc1634a0f0c7084636326cb99c66c` | **AGPL-3.0** (`LICENSE-AGPL`) | Nx monorepo, Angular 14, Ionic 7, Capacitor 6, `@asymmetrik/ngx-leaflet`, `leaflet.markercluster`, `@ionic/storage-angular` | Web & mobile client for Ushahidi Platform |
| **FixMyStreet** *(existing ref)* | `a574aa3684fef1d279f869702b2e82be407ce3cf` | **AGPL-3.0** (`LICENSE.txt`) | Perl (Catalyst, Moo, DBIx::Class), PostgreSQL (+ PostGIS), OpenLayers 2, jQuery, ImageMagick | Municipal civic issue reporting, boundary routing & moderation |
| **agent-flow** *(existing ref)* | `adc019c95a10320aba739954da097adedebe1952` | **Apache-2.0** (`LICENSE`, `TRADEMARK.md`) | Next.js 16, React 19, TypeScript 5.7, Tailwind CSS v4, `d3-force` 3, HTML5 Canvas | Real-time & replayable workflow DAG, timeline & resource HUD |
| **Claude-Office** *(existing ref)* | `ff2b52f530ebaa30ca8a48445ec7384d1fbf43a6` | **MIT** (`LICENSE`, `NOTICE.md`) | React 18, TypeScript 5.5, Vite 8, Express 4, `ws`, `better-sqlite3`, Vitest | Pure-TS state-machine operations monitor & approval HUD |

### Key Inspected File Paths by Repository

- **DIGIT CCRS (`Citizen-Complaint-Resolution-System`):**
  - Backend core & multi-domain: `backend/pgr-services/src/main/java/org/egov/pgr/service/{PGRService.java, WorkflowService.java, EscalationService.java, EscalationConfigurationService.java, ExtendedAttributesValidationService.java, EncryptionDecryptionService.java, EmployeeContextService.java}`
  - Analytics & KPI engine: `backend/pgr-services/ANALYTICS-QUERY-API.md`, `backend/pgr-services/src/main/java/org/egov/pgr/analytics/{AnalyticsController.java, AnalyticsCatalog.java, AnalyticsPlanner.java, KpiCatalogService.java, KpiQueryComposer.java, BusinessCalendar.java, AnalyticsRowScopeResolver.java}`
  - DB grains & audit: `backend/pgr-services/src/main/resources/db/migration/{V20260422000000__create_dashboard_mvs.sql, V20260608000000__create_v2_grain_mvs.sql, V20260708000000__sla_and_hierarchy_grains.sql, V20260810000000__tenant_business_calendar_grains.sql}`, `configs/egov-persister/audit-service-persister.yml`
  - Frontend PGR Micro-UI: `frontend/micro-ui/web/micro-ui-internals/packages/modules/pgr/src/pages/citizen/{Create/*, Rating/Rating.js, ReopenComplaint/index.js}`, `pages/employee/{PGRInbox.js, PGRDetails.js}`, `components/{ComplaintLocationMap.js, ActionUploadComponent.js, TimeLine.js, inbox/Filter.js}`
- **Sahana Eden (`eden`):**
  - Domain schemas: `modules/s3db/{irs.py, req.py, cr.py, hms.py, water.py, disease.py, project.py, supply.py, gis.py, sync.py}`, `modules/templates/SAFIRE/config.py`
  - GIS & visualization: `modules/core/gis/{base.py, layers.py}`, `static/scripts/S3/{s3.ui.gis.js, s3.ui.pivottable.js, s3.ui.charts.js, s3.ui.timeplot.js}`
  - Analytics, calendar & export: `modules/core/filters/{base.py, date.py, location.py, options.py}`, `modules/core/methods/{report.py, timeplot.py, summary.py, organizer.py, mobile.py, xforms.py}`, `modules/core/formats/{pdf.py, xlsx.py, shp.py}`
  - Privacy & audit: `modules/core/aaa/{audit.py, consent.py, permissions.py}`, `modules/core/methods/anonymize.py`
- **Ushahidi (`ushahidi-platform` & `platform-client-mzima`):**
  - Backend entities & usecases: `src/Ushahidi/Core/Entity/{Form.php, FormAttribute.php, FormStage.php, FormRole.php, Layer.php, Media.php, Post.php, PostLock.php, SavedSearch.php, Tag.php, TargetedSurveyState.php}`, `src/Ushahidi/Core/Usecase/Post/{StatsPost.php, ExportPost.php, CreatePostLock.php}`
  - Frontend map, activity & offline: `apps/web-mzima-client/src/app/map/map.component.ts`, `apps/web-mzima-client/src/app/activity/{activity.component.ts, activity-timeline/, bar-chart/}`, `apps/mobile-mzima-client/src/app/app.component.ts`
- **FixMyStreet, `agent-flow`, `Claude-Office`:**
  - FixMyStreet: `perllib/FixMyStreet/{WorkingDays.pm, ImageMagick.pm, Reporting.pm, Geocode.pm, MapIt.pm}`, `App/Controller/{Moderate.pm, Location.pm, Dashboard.pm}`, `web/js/{geolocation.js, duplicates.js, offline_draft.js, map-OpenLayers.js}`, `db/fixture-postgis.sql`
  - `agent-flow`: `web/hooks/{use-virtual-list.ts, use-canvas-camera.ts, use-keyboard-shortcuts.ts}`, `web/components/agent-visualizer/{canvas.tsx, timeline-panel.tsx, file-attention-panel.tsx}`, `web/lib/timeline-models.ts`, `scripts/telemetry/sanitize.ts`
  - `Claude-Office`: `src/{i18n.ts, permissions.ts, incident.ts, taskBoard.ts, meters.ts, recap.ts, officeReducer.ts}`, `tests/hardcoded-strings.test.ts`

---

## 3. Multi-Domain Capability Analysis

LokSuno serves a **multi-department civic portal** (roads, water supply, drainage/sanitation, solid waste/garbage, electricity/streetlights, public health, environmental issues, infrastructure, emergency response, social welfare, and general administration). An honest evaluation of how each project supports multiple domains—beyond superficial "custom form" claims—follows:

| Platform | How Multi-Domain Is Modeled | Real Multi-Department Routing, SLAs & Workflows? | Honest Assessment for LokSuno |
| :--- | :--- | :--- | :--- |
| **DIGIT CCRS** | MDMS `ComplaintTemplateTypeConfig` + `ExtendedAttributesValidationService.java` defines per-category fields, data types, and `x-security` encryption rules. `EmployeeContextService.java` scopes staff by `department` and boundary hierarchy. | **Yes — Strongest.** Distinct departments, per-category SLA hours, automated `EscalationService` ladders, and `BusinessCalendar` per tenant. | **Best fit.** Directly supports roads, water, drainage, garbage, electricity, health, etc., with distinct department queues, custom attributes, and SLA rules. |
| **Sahana Eden** | Separate `modules/s3db/*.py` tables per domain (`water.py`, `hms.py`, `disease.py`, `irs.py`, `cr.py`, `req.py`) enabled via template `config.py` (e.g., `SAFIRE`). | **Partial (Organization-centric).** Strong RBAC and agency/facility routing, but built around humanitarian emergencies/logistics rather than municipal citizen SLAs. | **Good for GIS/analytics**, too heavyweight/emergency-focused as a municipal workflow model. |
| **Ushahidi Platform + Mzima** | Dynamic `Form` + `FormAttribute` + `FormStage` builder lets admins define surveys for any topic (water, roads, health, election, etc.). | **No.** `FormStage` is a generic task/stage bucket; there is no department entity, no boundary-to-department auto-routing, no SLA calendar, and no officer workload queue. | **Weak for operations.** Configurable intake form ≠ multi-department grievance redressal. |
| **FixMyStreet** | Category-to-council-department email/Open311 mapping + `cobrand` configuration per municipality. | **Partial.** Routes to external municipal back-offices via Open311/email and computes `WorkingDays.pm` SLAs, but internal multi-department officer queues are minimal. | **Strong for intake & routing**, weak for internal multi-department analytics. |
| **agent-flow / Claude-Office** | Domain-agnostic workflow/task state machines. | **Not applicable.** Neither has civic domains, departments, or citizen workflows. | Useful only for UI/state-machine primitives. |

---

## 4. Feature-by-Feature Reuse Matrix (27 LokSuno Features)

**Classification Legend:**
- **A — Direct Code Reuse:** TypeScript/React/Python code can be adapted with minimal rewriting (compatible stack & permissive license).
- **B — Pattern / Architecture Reuse:** Re-implement the proven schema, SQL grain, algorithm, or UX flow in LokSuno's FastAPI + React 19 + Supabase stack.
- **C — Partial / Needs Heavy Adaptation:** Reference covers only part of the requirement or has major domain gaps.
- **D — Incompatible Stack / License Block:** Useful only as conceptual inspiration; direct copying blocked by AGPL-3.0 or legacy stack.
- **E — Not Present:** Capability does not exist in the inspected repository.

| ID | LokSuno Feature | DIGIT CCRS (MIT) | Sahana Eden (MIT) | Ushahidi + Mzima (AGPL-3.0) | FixMyStreet (AGPL-3.0) | `agent-flow` (Apache-2.0) / `Claude-Office` (MIT) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **C1** | Secure Evidence Upload | **B** (`ActionUploadComponent.js`, `V20260405084400`) | **C** (`doc_image`, crop widget) | **C** (`Media.php`, `PostValueMedia.php`) | **B** (`ImageMagick.pm` EXIF `strip()`, `redact()`, `PhotoStorage.pm`) | **E** |
| **C4** | Multilingual Interface | **B** (`react-i18next` `useTranslation`) | **C** (`web2py` `T()`) | **D** (`@ngx-translate/core`) | **C** (`gettext` `.po`) | **A** (`Claude-Office/src/i18n.ts`, `hardcoded-strings.test.ts`) |
| **C8** | Citizen–Dept Communication | **B** (`PGRWorkflowModal.js`, `TimeLine.js`) | **C** (`msg` module) | **C** (`Message.php` outbound only) | **B** (problem updates/comments) | **E** |
| **C9** | Resolution Feedback & Dispute | **B** (`Rating/Rating.js`, `ReopenComplaint/`) | **E** | **E** | **C** (report reopen/fixed state) | **E** |
| **C11** | Grievance PDF Receipt | **B** (`fetchDataAndSetParams.js` PDF download) | **B** (`modules/core/formats/pdf.py`) | **E** | **E** | **E** |
| **C12** | Accessibility Controls | **C** (basic ARIA in `@egovernments/digit-ui-react-components`) | **E** | **C** (Angular Material a11y) | **B** (progressive HTML enhancement) | **C** (`use-keyboard-shortcuts.ts` in `agent-flow`) |
| **G1** | GPS Map Picker | **B** (`ComplaintLocationMap.js` + Nominatim) | **B** (`s3.gis.latlon.js`, `gis_location`) | **D** (`ngx-leaflet` + Capacitor Geolocation) | **B** (`geolocation.js`, `map-OpenLayers.js`, `Location.pm` Plus Codes) | **E** |
| **G5** | Multiple Map Layers | **E** (single OSM tile layer) | **B** (`modules/core/gis/layers.py`, `s3.ui.gis.js`) | **D** (`Layer.php`, `map.component.ts` `mapLayers`) | **C** (`OSM.pm`, aerial/WMTS) | **E** |
| **G6** | Geo Heatmaps & Clustering | **E** | **B** (`s3.ui.gis.js` `cluster_distance`) | **D** (`leaflet.markercluster` in `map.component.ts`) | **B** (`fixture-postgis.sql` `ST_DWithin`, `duplicates.js`) | **E** |
| **G9** | Dept Service-Area Visualization | **C** (boundary hierarchy in MDMS, no polygon map) | **B** (`gis_location` L0–L5 polygons/WKT) | **C** (`Layer.php` GeoJSON overlay, no dept link) | **B** (`MapIt.pm` council polygons) | **E** |
| **G10** | Time-Based Geographic Views | **E** | **C** (`TimePlot` + map in `S3Summary`) | **C** (`activity-timeline` separate from map) | **E** | **B** (`agent-flow/timeline-panel.tsx` time-scrubber pattern) |
| **O1** | Officer Auth & Scope | **B** (`EmployeeContextService.java`, Keycloak) | **B** (`modules/core/aaa/permissions.py`) | **D** (Laravel Passport `Role.php`) | **C** (council staff auth) | **C** (`Claude-Office` viewer/operator separation) |
| **O2** | Dept Routing & Assignment | **B** (`PGRService.java`, `WorkflowService.java`) | **C** (`irs.py` / `req.py` org routing) | **E** | **B** (`Council.pm` + `MapIt.pm`) | **E** |
| **O5** | Status Transitions & SLA | **B** (`EscalationService.java`, `EscalationScheduler.java`) | **C** (task/dispatch status) | **C** (`FormStage.php` custom stages) | **B** (`WorkingDays.pm` holiday/weekend SLA) | **A** (`Claude-Office/src/permissions.ts` state machine) |
| **O7** | Department Work Queue | **B** (`PGRInbox.js`, `DesktopInbox.js`, `Filter.js`) | **B** (`modules/core/filters/*`) | **C** (`SavedSearch.php`, `Set.php`) | **C** (council admin queue) | **A** (`agent-flow/use-virtual-list.ts`, `Claude-Office/taskBoard.ts`) |
| **O8** | Officer Workload Distribution | **B** (`AnalyticsController` per-officer holding time) | **C** (`hrm.py` staff allocation) | **E** | **E** | **C** (`Claude-Office/meters.ts`) |
| **O13** | Priority Work Queue | **B** (`V20260623120000__open_complaint_age_buckets.sql`) | **B** (`SAFIRE` `PRIO1`–`PRION`) | **E** | **E** | **A** (`Claude-Office/src/incident.ts` threshold escalation) |
| **O15** | Dept Performance Comparison | **B** (`complaint_facts`, `KpiCatalogService.java`, `DashboardPack.java`) | **B** (`S3Report` pivot by org/dept) | **E** | **B** (`Reporting.pm`, `Dashboard.pm`) | **E** |
| **O16** | Officer Workload Calendar | **E** | **B** (`modules/core/methods/organizer.py`) | **E** | **E** | **E** |
| **P1** | Audit History | **B** (`audit-service-persister.yml` `eg_audit_logs`) | **B** (`modules/core/aaa/audit.py` `S3Audit`) | **E** | **B** (`Moderate.pm` `admin_log`) | **A** (`agent-flow/sanitize.ts`, `timeline-models.ts`) |
| **P2** | Before/After Audit Comparison | **C** (`keyvaluemap` JSONB only, no diff UI) | **B** (`S3Audit` `old_value` / `new_value`) | **E** | **B** (`Moderate.pm` `moderation_original_data`) | **A** (`Claude-Office/permissions.ts` `resolved_elsewhere`) |
| **P9** | Complaint Correction History | **C** (`TimeLine.js` workflow transitions only) | **B** (`S3Audit` per-record history) | **E** | **B** (`Moderate.pm` rollback history) | **E** |
| **V6** | Interactive Pivot Reports | **B** (`POST /v2/analytics/_query` dynamic `GROUP BY`) | **B** (`modules/core/methods/report.py` `S3Report`) | **E** | **E** | **E** |
| **V7** | Historical Trend Analysis | **B** (`complaint_open_state_daily` backlog/aging) | **B** (`modules/core/methods/timeplot.py`) | **C** (`StatsPost.php`, `bar-chart/`) | **C** (`Reporting.pm` monthly CSV) | **A** (`agent-flow/timeline-panel.tsx`, `Claude-Office/recap.ts`) |
| **V8** | Department Scorecards | **B** (`DashboardPack.java`, `AnalyticsCatalog.java`) | **B** (`modules/core/methods/summary.py`) | **E** | **B** (`Dashboard.pm`) | **E** |
| **V9** | Analytics Drill-Down | **B** (`_schema` + `_query` batch drill-down) | **B** (`s3.ui.pivottable.js` `exploreChart`) | **E** | **E** | **A** (`agent-flow/use-canvas-camera.ts`) |
| **I7** | Offline Field-Staff Capture | **E** | **B** (`sync.py`, `xforms.py`, `mobile.py`) | **D** (`mobile-mzima-client/app.component.ts` `PENDING_POST_KEY`) | **B** (`offline_draft.js` `idbKeyval` IndexedDB) | **E** |

---

## 5. Technology & Licence Compatibility Review

LokSuno's verified stack is **React 19.3 + TypeScript 6.0 + Vite 8.3 + Tailwind CSS 4.3** (`frontend/package.json`) and **Python >=3.14 + FastAPI + psycopg 3 + SQLAlchemy 2 + fpdf2 + Supabase PostgreSQL/PostGIS** (`backend/pyproject.toml`).

| Project | License | Copyleft / Notice Obligations | Stack Compatibility with LokSuno |
| :--- | :--- | :--- | :--- |
| **DIGIT CCRS** | **MIT** | Permissive; retain copyright/MIT notice if porting code or configs verbatim. | **Backend/Frontend Runtime Incompatible** (Java 17/Spring Boot + React 17), but **SQL/PostgreSQL materialized views & JSON analytics grammar** are 100% compatible with LokSuno's PostgreSQL. |
| **Sahana Eden** | **MIT** | Permissive; retain copyright/MIT notice. | **Framework Incompatible** (Python web2py/S3DAL + jQuery UI + D3 v3), **PostGIS SQL & domain architecture** are compatible. |
| **Ushahidi Platform & Mzima** | **AGPL-3.0** | **Strong network copyleft.** Incorporating AGPL code requires releasing LokSuno's entire source under AGPL-3.0. | **Incompatible** (PHP/Laravel 8 + Angular 14/Ionic 7 + AGPL-3.0). **Do not copy code.** |
| **FixMyStreet** | **AGPL-3.0** | **Strong network copyleft.** Never copy Perl/JS source files; clean-room re-implement algorithms only. | **Incompatible** (Perl/Catalyst + OL2 + AGPL-3.0). Clean-room Python/TS re-implementation only. |
| **agent-flow** | **Apache-2.0** | Permissive + patent grant; respect `TRADEMARK.md` (omit "Agent Flow" branding/logos). | **Directly Compatible** (React 19 + TypeScript + Tailwind v4). |
| **Claude-Office** | **MIT** | Permissive; respect `NOTICE.md` (exclude Dunder Mifflin sprites/quotes). | **Directly Compatible** (TypeScript + React + Vitest). |

---

## 6. Reusable Implementation Shortlist

1. **CCRS 3-Grain Analytics & Dynamic Query Catalog (`V6`, `V7`, `V8`, `V9`, `O15`):**
   - Port `complaint_facts`, `complaint_events`, and `complaint_open_state_daily` (`V20260608000000__create_v2_grain_mvs.sql`, `ANALYTICS-QUERY-API.md`) into LokSuno PostgreSQL views/queries, keeping `AnalyticsCatalog`-style allowlisted column validation in FastAPI to prevent SQL injection.
2. **CCRS MDMS Extended Attributes & Escalation Ladder (`O2`, `O5`, `O13`):**
   - Port `ExtendedAttributesValidationService.java` + `EscalationService.java` patterns to support department-specific fields and automated SLA escalation on top of LokSuno's `app.department_sla_calendars`.
3. **FixMyStreet Working-Days SLA & Pillow EXIF/Redaction Pipeline (`C1`, `O5`):**
   - Clean-room Python implementation of `WorkingDays.pm` (using `app.holiday_calendars`) and `ImageMagick.pm` (`Pillow` EXIF strip + bounding-box redaction before Supabase Storage).
4. **Sahana Eden `S3Audit` Before/After Diff & `S3Summary` Multi-Widget Architecture (`P1`, `P2`, `P9`, `V6–V9`):**
   - Adopt `old_value`/`new_value` structured diff storage (`modules/core/aaa/audit.py`) and unified Filter + Table + Map + Pivot + Trend tabs (`summary.py`).
5. **`Claude-Office` & `agent-flow` Pure TypeScript/React 19 Modules (`C4`, `O7`, `O13`, `P1`):**
   - Directly adapt `Claude-Office/src/i18n.ts` + `tests/hardcoded-strings.test.ts` for `en`/`hi`/`mr`, `incident.ts` for SLA surge banners, `permissions.ts` for optimistic concurrency (`version`), and `agent-flow`'s `use-virtual-list.ts` + `sanitize.ts`.

---

## 7. Recommended Implementation Strategy

1. **Keep LokSuno's Core Stack Clean:** Never introduce Java/Spring, PHP/Laravel, web2py, Angular, or AGPL-3.0 code into `hackfusion-grievance-platform`.
2. **Prioritize High-Leverage Pattern Ports:**
   - **Phase A (Low friction, immediate reuse):** Adapt `Claude-Office` `i18n.ts` (`C4`) + `agent-flow` `use-virtual-list.ts` & `sanitize.ts` (`O7`, `P1`), and clean-room port FixMyStreet `WorkingDays.pm` + `Pillow` EXIF stripping (`C1`, `O5`).
   - **Phase B (Analytics & Multi-Domain Ops):** Implement CCRS's 3-grain analytics model (`complaint_facts`, `complaint_events`, `complaint_open_state_daily`) + allowlisted JSON query catalog in FastAPI (`V6–V9`, `O15`), and Eden's `S3Audit` before/after diff model (`P2`, `P9`).
   - **Phase C (Geospatial & Offline):** Use `leaflet` + `leaflet.markercluster` (BSD-2/MIT) for `G1/G5/G6/G10` with strict `is_sensitive` coordinate masking, and `idb`/IndexedDB outbox sync (`I7`) modeled after `offline_draft.js` and `mobile-mzima-client`'s `PENDING_POST_KEY` retry pattern.
3. **Enforce Data Integrity:** Never fabricate Nanded taluka polygons (`G9`) or synthetic department coverage; keep `LOCALITY_FALLBACK` and explicit "unverified boundary" indicators until official LGD/OSM GeoJSON boundaries are imported.
