# LokSuno — Reference Repository Feature Discovery & USP Analysis

- **Date:** 2026-11-28
- **Scope:** Read-only architectural, functional, geographical, UI/visualisation, dependency, and security/privacy evaluation across four cloned reference repositories compared against the current **LokSuno** citizen grievance platform baseline.
- **Boundary:** Research and feature discovery only. No application code, database migrations, packages, seeds, or reference clones were modified, and all AI/agentic capabilities remain strictly deferred.

---

## 1. Executive Summary

LokSuno's Phase 1 citizen MVP currently provides a real, end-to-end manual civic grievance portal built on React 19 + Tailwind CSS v4, FastAPI + psycopg 3, and hosted Supabase PostgreSQL (`ap-south-1`, `derkqrxjvjwyhkpbugsf`) with PostGIS (`extensions.geography`), `pgvector`, Row-Level Security (RLS), and 850 imported HackFusion reference records (30 categories, 20 departments, 16 Nanded taluka jurisdictions, 800 historical grievances). However, operational workflows, live geospatial UI, media storage, officer triage, SLA automation, analytics dashboards, and agent observability remain unbuilt at the UI/API layer despite substantial database schema preparation in migrations `0001`–`0008`.

Inspecting the four reference codebases shows four sharply complementary strengths:

1. **FixMyStreet (`fixmystreet`)** is the strongest domain match for citizen grievance capture, reverse/forward geocoding, browser GPS, Google Plus Code decoding (`Geo::OLC`), spatial nearby-duplicate detection, working-day SLA calculation excluding weekends/public holidays, photo EXIF stripping & face/plate redaction, offline draft recovery, and municipal Open311 routing.
2. **Sahana Eden (`eden`)** is the strongest reference for enterprise PostGIS geospatial hierarchy modeling (`gis_location` L0–L5 + `ST_DWithin` / WKT / GeoJSON), multi-layer map widgets, multi-dimensional interactive filters, pivot tables & NVD3/D3 time-series analytics, consent management, record anonymization, and granular RBAC/audit policies.
3. **Agent Flow (`agent-flow`)** provides a modern React 19 / TypeScript / Tailwind v4 interactive `d3-force` + 60fps HTML5 Canvas DAG & timeline replay engine with exact-measurement virtual lists, camera fit-to-selection, and telemetry string sanitization—all directly compatible with LokSuno's frontend stack once adapted to officer/execution-audit workflows.
4. **Claude-Office (`Claude-Office`)** contributes clean pure-TypeScript/Node architectural patterns: side-effect-isolated state reducers (`{ state, effects }`), `useSyncExternalStore` external telemetry/kanban stores, HMAC-verified human-in-the-loop approval state machines (`permission_request` / `permission_resolved`), threshold-based incident escalation (`incident.ts`), daily recap aggregation, and lightweight 13-language JSON i18n with automated hardcoded-string checks.

Because FixMyStreet (Perl/Catalyst, AGPL-3.0) and Sahana Eden (Python/web2py, MIT) sit on legacy web frameworks, their **code cannot be dropped directly** into LokSuno's FastAPI + React codebase; rather, their **SQL patterns, schemas, domain workflows, and UX flows** should be re-implemented cleanly in Python/TypeScript, whereas selected **pure TypeScript modules and React patterns** from `Claude-Office` (MIT, excluding Dunder Mifflin fan assets) and `agent-flow` (Apache-2.0, excluding trademarks) are directly portable.

---

## 2. Repository-by-Repository Overview

| Repository | Local Clone Path | Inspected Commit (`HEAD`) | Primary Stack | License & Notice Constraints | Core Domain |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Claude-Office** | `HackFusion-Reference-Audit/Claude-Office` | `ff2b52f530ebaa30ca8a48445ec7384d1fbf43a6` | React 18, TypeScript 5.5, Vite 8, Express 4, `ws`, `better-sqlite3`, Electron, Vitest | **MIT** (`LICENSE`); **`NOTICE.md` excludes** Dunder Mifflin sprites/props & quotes in `src/theme.ts` | Live pixel-art AI session & permission operations monitor |
| **Agent Flow** | `HackFusion-Reference-Audit/agent-flow` | `adc019c95a10320aba739954da097adedebe1952` | Next.js 16, React 19, TypeScript 5.7, Tailwind CSS v4, `d3-force` 3, HTML5 Canvas, VS Code extension | **Apache-2.0** (`LICENSE`); **`TRADEMARK.md`** forbids using "Agent Flow" name/logos in derivatives | Real-time & replayable multi-agent workflow DAG, tool/cost, & timeline visualizer |
| **FixMyStreet** | `HackFusion-Reference-Audit/fixmystreet` | `a574aa3684fef1d279f869702b2e82be407ce3cf` | Perl (Catalyst, Moo, DBIx::Class), PostgreSQL (+ optional PostGIS), OpenLayers 2, jQuery, ImageMagick | **AGPL-3.0** (`LICENSE.txt`, UK Citizens Online Democracy / mySociety) | Citizen civic issue reporting, council boundary routing, moderation, Open311 dispatch |
| **Sahana Eden** | `HackFusion-Reference-Audit/eden` | `5cc0fe1d2cf7cc4d58c6939a6e8d085b7d3c00a9` | Python (web2py / S3DAL), PostgreSQL (+ optional PostGIS), OpenLayers 2 / WIP OL6 + GeoExt, D3 3.4.9 / NVD3 1.8.5, jQuery UI | **MIT** (`LICENSE`, Sahana Software Foundation) | Humanitarian emergency management, GIS/IRS incident & logistics platform |
| **LokSuno (Baseline)** | `Project/hackfusion-grievance-platform` | Current workspace (`M1` citizen MVP + live DB) | React 19.3, TypeScript 6, Vite 8, Tailwind CSS 4.3, FastAPI, psycopg 3, PyJWT, Hosted Supabase PostgreSQL (`postgis 3.3.7`, `vector 0.8.2`) | Project repository (`hackfusion-grievance-platform`) | Citizen grievance portal for Nanded district (`source_raw.*` + `app.*` with RLS) |

---

## 3. USP & Major Feature Lists

### 3.1 Claude-Office
- **USP:** Turns opaque background execution into an immediately legible operational control room powered by pure, React-free deterministic state machines (`officeReducer.ts`, `incident.ts`, `permissions.ts`, `taskBoard.ts`, `meters.ts`) with strict security separation between viewer telemetry and operator control tokens.
- **Verified Features:**
  - Pure event reducer `reduceOffice` returning `{ state, effects }` (`src/officeReducer.ts`) so state transitions are unit-tested in Node (`tests/officeReducer.test.ts`).
  - Human-in-the-loop approval lifecycle (`src/permissions.ts`, `server/permissions.js`): pending requests, deadline extension, optimistic UI decisions (`allow`, `allow-remember`, `deny`), server-enforced HMAC proofs, and terminal preemption (`resolved_elsewhere`).
  - Automated incident mode state machine (`src/incident.ts`): activates on failure thresholds (3 failures within 5 min or deploy failure), tracks red targets, auto-clears after timeout or green recovery, and computes `IncidentSummary`.
  - Kanban whiteboard external store (`src/taskBoard.ts`): `useSyncExternalStore` subscription across `pending`, `in_progress`, `completed` columns with blocker tracking (`blockedBy`).
  - Telemetry meters (`src/meters.ts`) and daily recap aggregation (`src/recap.ts`) summarizing activity counts and cost.
  - 13-locale JSON i18n system (`src/i18n.ts`, `locales/*.json`) verified by automated `tests/hardcoded-strings.test.ts`.
  - WAL-mode SQLite message/thread store with umask `0600` hardening (`server/chat-db.js`) and transcript tail reader with strict path validation (`server/transcript.js`).

### 3.2 Agent Flow
- **USP:** High-frame-rate (60fps) decoupled Canvas physics + React HUD for inspecting hierarchical multi-step workflows, timelines, and artifact hotspots without React re-render bottlenecks.
- **Verified Features:**
  - `d3-force` + `requestAnimationFrame` decoupled state via `frameRef` throttled to ~4 Hz React UI updates (`web/hooks/use-agent-simulation.ts`, `web/components/agent-visualizer/canvas.tsx`).
  - Execution Gantt/timeline canvas panel (`web/components/agent-visualizer/timeline-panel.tsx`) with adaptive time ticks and model/step tooltips.
  - File/resource attention heatmap panel (`web/components/agent-visualizer/file-attention-panel.tsx`) ranking accessed resources by reads/edits/cost bars.
  - Exact-measurement virtualized list hook (`web/hooks/use-virtual-list.ts`) using `ResizeObserver` + overscan and sticky auto-scroll pinning (zero fixed-height assumptions).
  - Camera pan/zoom/auto-fit-to-subtree hook (`web/hooks/use-canvas-camera.ts`) and global keyboard shortcut controller (`web/hooks/use-keyboard-shortcuts.ts`: play/pause, zoom-to-fit, speed 0.5x–4x, panel toggles).
  - Timeline model formatting (`web/lib/timeline-models.ts`) and log/telemetry input sanitization (`scripts/telemetry/sanitize.ts`).

### 3.3 FixMyStreet
- **USP:** Field-proven public civic issue intake and municipal routing workflow engineered around real citizen friction: fuzzy location search (including Plus Codes & lat/lon), visual duplicate deflection before submission, council boundary dispatch, photo EXIF privacy, and public updates.
- **Verified Features:**
  - Browser HTML5 Geolocation over HTTPS with translated error handling (`web/js/geolocation.js`).
  - Pluggable forward & reverse geocoding (`perllib/FixMyStreet/Geocode.pm`, `Geocode/OSM.pm`, `Geocode/Google.pm`, `Geocode/Bing.pm`, `Geocode/OSPlaces.pm`) plus 7-day filesystem MD5 response cache (`GEO_CACHE`).
  - Google Plus Code (`Geo::OLC`) full & short-code decoding alongside raw `lat,lon` parsing (`perllib/FixMyStreet/App/Controller/Location.pm`).
  - Point-in-polygon administrative boundary routing via MapIt (`perllib/FixMyStreet/MapIt.pm`, `App/Controller/Council.pm`).
  - Spatial nearby-report duplicate detection in public report creation (250 m default) and inspector triage (1000 m default) via `web/js/duplicates.js` and PostgreSQL `problem_find_nearby` / PostGIS `ST_DWithin` (`db/schema_0033-speed-up-nearby.sql`, `db/fixture-postgis.sql`).
  - Offline draft capture using IndexedDB (`idbKeyval` in `web/js/offline_draft.js`) allowing citizens to resume offline drafts once location is set.
  - Council moderation with field-level diffing & rollback snapshots (`moderation_original_data` + `admin_log` in `perllib/FixMyStreet/App/Controller/Moderate.pm`).
  - ImageMagick pipeline (`perllib/FixMyStreet/ImageMagick.pm`): auto-orient, thumbnail resize, EXIF metadata stripping (`strip()`), and interactive bounding-box redaction (`redact()`).
  - Working-day SLA utility excluding weekends/Saturdays & public holidays (`perllib/FixMyStreet/WorkingDays.pm`), CSV reporting & staff analytics (`perllib/FixMyStreet/Reporting.pm`, `Controller/Dashboard.pm`), Open311 municipal dispatch (`SendReport/Open311.pm`), and PostgreSQL GIN full-text search index (`problem_fulltext_idx`).

### 3.4 Sahana Eden
- **USP:** Multi-agency incident, resource, and hierarchical GIS platform supporting offline/low-bandwidth sync, multi-paradigm analytics (`S3Summary`: table + map + pivot + chart), and granular consent/anonymization compliance.
- **Verified Features:**
  - Hierarchical `gis_location` model supporting Points, Polygons, MultiPolygons, WKT, bounding boxes, and L0–L5 administrative levels (`modules/s3db/gis.py`) plus `ST_DWithin` PostGIS lookup (`modules/core/gis/base.py`).
  - Multi-layer map architecture (`modules/core/gis/layers.py`, `static/scripts/S3/s3.ui.gis.js`) supporting OSM, Bing, Google, WMS, TMS, XYZ, GeoJSON, GeoRSS, GPX, KML, Shapefile, OpenWeatherMap, plus client marker clustering (`cluster_distance`, `cluster_threshold`).
  - Structured Incident Reporting (`modules/s3db/irs.py`) using standardized hierarchical emergency taxonomies (`irs_incident_type_opts`) and Needs/Requisition matching (`modules/s3db/req.py`).
  - Interactive multi-widget filter bar (`modules/core/filters/base.py`, `date.py`, `location.py`, `options.py`, `text.py`, `valuerange.py`), Pivot Table engine with D3/NVD3 drill-down (`modules/core/methods/report.py`, `s3.ui.pivottable.js`, `s3.ui.charts.js`), TimePlot time-series engine (`modules/core/methods/timeplot.py`), and unified Summary tabs (`modules/core/methods/summary.py`).
  - Multi-format data exports (`modules/core/formats/`: `pdf.py`, `xlsx.py`, `xls.py`, `shp.py`, `svg.py`, `card.py`, `xml.py`).
  - Privacy & Governance suite: explicit consent tracking (`modules/core/aaa/consent.py`, `s3.ui.consent.js`), rule-based record anonymization (`modules/core/methods/anonymize.py`), audit logging (`modules/core/aaa/audit.py`), and configurable 7-tier RBAC policies (`modules/templates/SAFIRE/config.py`).

### 3.5 LokSuno Current Baseline (Observed in `Project/hackfusion-grievance-platform`)
- **Implemented:** Supabase Magic Link authentication (`CitizenAuthPanel.tsx`, `authService.ts`), FastAPI JWT/JWKS validation (`auth.py`), citizen profile creation/editing (`ProfileScreen.tsx`), category & 16-taluka jurisdiction catalog endpoints (`citizen.py`), manual grievance submission with transactional `app.grievance_locations` insert + `app.grievance_status_history` audit trail (`citizen_service.py`), My Grievances list & Grievance Detail timeline (`MyGrievancesScreen.tsx`, `GrievanceDetailScreen.tsx`), and idempotent CSV import (`import_source_data.py`).
- **Schema Present Without UI/API Wiring:** `app.jurisdictions.boundary` (`NULL` for all 16 seeded Nanded talukas), `app.grievance_locations.exact_point` (`geography(Point, 4326)`, `BROWSER_GPS_CONFIRMED` / `LOCALITY_FALLBACK` / `UNKNOWN`, consent/confirmation constraints), `app.incidents` & `app.incident_grievance_links`, `app.department_sla_calendars` & `app.holiday_calendars`, `app.grievance_attachments`, `app.notifications`, `app.workflow_runs`, `app.execution_events`, `app.audit_events`, and `app.ai_assessments` / `app.policy_decisions`.

---

## 4. Geographical Capability Deep Dive

| Dimension | Claude-Office | Agent Flow | FixMyStreet | Sahana Eden | LokSuno (Current) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **PostGIS / Spatial DB** | **Not present** | **Not present** | **Partially implemented** (`db/fixture-postgis.sql` adds `ST_DWithin` + GiST geography index; core fallback in `schema_0033-speed-up-nearby.sql` uses functional `radians(latitude), radians(longitude)` great-circle SQL) | **Implemented** (`gis_location.the_geom` when `get_gis_spatialdb()` is enabled + `ST_DWithin` in `modules/core/gis/base.py`) | **Partially implemented** (DB only: `postgis 3.3.7` enabled, `jurisdictions.boundary` `MultiPolygon(4326)` currently `NULL`, `grievance_locations.exact_point` `Point(4326)` ready but UI submits `UNKNOWN` without coords) |
| **Geometry Types & SRID** | **Not applicable** | **Not applicable** | WGS84 `EPSG:4326` lat/lon points + UK BNG `EPSG:27700` & Swiss `CH1903+` transform; polygon boundaries externalized to MapIt | Points, LineString, Polygon, MultiPoint, MultiLineString, MultiPolygon, GeometryCollection, WKT, `the_geom`, bbox | `EPSG:4326` `geography(Point)` on `grievance_locations`; `geography(MultiPolygon)` on `jurisdictions` |
| **Spatial Indexing & Nearby Search** | **Not present** | **Not present** | `problem_location_gist_idx` GiST index (PostGIS) or `problem_radians_latitude_longitude_idx` + `problem_find_nearby(lat, lon, dist)` | BBox pre-filter + PostGIS `ST_DWithin` index scan | **Integration required** (`idx_grievance_locations_exact_point_gist` exists in `0005`; no nearby query endpoint yet) |
| **Interactive Web Map Library** | **Not present** | **Not present** (Canvas graph only) | **Implemented** — OpenLayers 2 (`data/openlayers.fixmystreet.cfg`, `web/js/map-OpenLayers.js`) with draggable report pin & bbox refresh | **Implemented** — OpenLayers 2 (`OpenLayers.js`) + WIP OpenLayers 6 (`ol.js` in `static/scripts/S3/s3.ui.gis.js`) + GeoExt | **Not present** |
| **Tile & Layer Providers** | **Not present** | **Not present** | OSM (`tile.openstreetmap.org`), OSM Aerial, Ordnance Survey API, Bing, Google, WMTS/WFS | OSM, Google, Bing, TMS, WMS, WMTS, XYZ, GeoRSS, GeoJSON, KML, GPX, Shapefile, OpenWeatherMap | **Not present** |
| **Forward Geocoding** | **Not present** | **Not present** | **Implemented** — Nominatim (`OSM.pm`), Google Maps (`Google.pm`), Bing (`Bing.pm`), OS Places, plus **Plus Codes (`Geo::OLC`)** & `lat,lon` parsing | **Implemented** — Nominatim, GeoNames, GoogleV3 via `geopy` (`modules/core/gis/base.py`) | **Not present** |
| **Reverse Geocoding** | **Not present** | **Not present** | **Implemented** — Nominatim `reverse?format=jsonv2&zoom=18` (`OSM.pm`) | Location hierarchy / coordinate representation | **Not present** |
| **Browser GPS Capture** | **Not present** | **Not present** | **Implemented** — HTTPS `navigator.geolocation.getCurrentPosition` (`enableHighAccuracy: true`, `timeout: 10000`, localized errors in `web/js/geolocation.js`) | **Partially implemented** — Coordinate / GPS widgets (`lat`, `lon`, `s3.gis.latlon.js`) | **Integration required** (`BROWSER_GPS_CONFIRMED` constraint `chk_gps_requires_consent_and_confirmation` exists in SQL, UI capture missing) |
| **Jurisdiction Polygon Routing** | **Not present** | **Not present** | **Implemented** via external MapIt service (`MapIt::call('point', "4326/$lon,$lat")`) | **Implemented** via `gis_location` L0–L5 hierarchy & parent/path containment | **Integration required** (No Nanded polygon GeoJSON imported yet; current CSV seed has `boundary = NULL` for 16 talukas) |
| **Spatial Privacy Controls** | **Not applicable** | **Not applicable** | EXIF coordinate stripping via ImageMagick `strip()`, optional `non_public` reports, truncated coordinates | `Auth` permissions on `gis_location` & anonymization hooks | **Partially implemented** (`is_sensitive`, `identity_hiding`, `broad_taluka`, `broad_locality`, explicit GPS consent timestamps) |

**Critical LokSuno Geospatial Gap:** LokSuno's seeded Nanded taluka catalog (`app.jurisdictions`) contains jurisdiction codes and names from the HackFusion dataset without polygon geometries (`boundary IS NULL`). Therefore, **synthetic Nanded boundaries or fabricated taluka coordinates must never be invented**. Until official LGD / OpenStreetMap / Census administrative boundaries are sourced and validated, LokSuno should support: (1) opt-in citizen GPS pin capture + interactive map pin adjustment stored in `exact_point`, (2) broad locality text + dropdown taluka selection as fallback (`LOCALITY_FALLBACK`), and (3) `ST_Contains` / `ST_DWithin` spatial routing **only once verified polygon data is imported**. *(Note: `Claude-Office/src/daylight.ts` contains a single static `latitude = 51.5` constant for sunrise/sunset UI styling; neither `Claude-Office` nor `agent-flow` has any GIS capability.)*

---

## 5. Visualisation & UI Capability Analysis

| System | Visualisation Engine | Strengths & Patterns Worth Borrowing | Limitations / Non-Transferable Elements |
| :--- | :--- | :--- | :--- |
| **Claude-Office** | Custom HTML/CSS pixel-art room + sprites (`App.tsx`, `AgentCard.tsx`, `TaskBoard.tsx`, `meters.ts`) | Clean separation between pure state (`officeReducer.ts`) and view via `useSyncExternalStore`; readable dense operational micro-cards (status badges, countdowns, daily recap popover); zero charting bloat | Game/pixel metaphors & Dunder Mifflin fan assets (`NOTICE.md`) are inappropriate for a serious public civic governance portal |
| **Agent Flow** | HTML5 2D Canvas + `d3-force` 3 + Bloom renderer + Tailwind v4 HUD (`AgentVisualizer`, `TimelinePanel`, `FileAttentionPanel`, `useVirtualList`) | **High applicability for future internal officer / audit consoles:** 60fps `frameRef` rendering decoupled from React state; Gantt execution timeline (`timeline-panel.tsx`); resource attention bars (`file-attention-panel.tsx`); `ResizeObserver`-exact virtual list (`use-virtual-list.ts`); keyboard shortcuts (`use-keyboard-shortcuts.ts`) | Dark neon/holographic glassmorphism (`COLORS.holoBase`) clashes with LokSuno's restrained civic white/navy citizen design; must stay strictly in internal ops consoles or be re-themed |
| **FixMyStreet** | Server-rendered templates + jQuery + OpenLayers 2 (`map-OpenLayers.js`, `duplicates.js`, `dashboard.js`, `fancybox.js`) | Pragmatic civic UX patterns: inline map-pin + live nearby-duplicate drawer during submission; progressive enhancement; mobile/offline IndexedDB draft cue banner (`offline_draft.js`); CSV stats table in `/dashboard` | Legacy jQuery + OpenLayers 2 (`data/openlayers.fixmystreet.cfg`) and Perl templates cannot be reused as code |
| **Sahana Eden** | D3 3.4.9 + NVD3 1.8.5 (`s3.ui.charts.js`, `s3.ui.pivottable.js`, `s3.ui.timeplot.js`) + OL2/OL6 + GeoExt + `S3Summary` | Unmatched **information architecture** for multi-agency analytics: combining Filter Form + Data Table + Map + Pivot Chart + TimePlot over one filtered query (`summary.py`), plus click-to-drill-down (`exploreChart`) | Legacy web2py + jQuery UI + obsolete D3 v3 / NVD3 stack; modern React should use clean SVG/Canvas or lightweight maintained libraries rather than porting NVD3 |
| **LokSuno (Current)** | React 19 + Tailwind CSS v4 (white background, navy typography `#0F2942`, blue primary actions, subtle borders) | Clean, restrained, zero-slop civic interface with tested auth & citizen CRUD flows | Currently table/card-only; no map view, no charts/metrics breakdown, no image gallery/lightbox, no i18n switcher |

---

## 6. Comparative Feature Matrix

Legend: `Implemented` | `Partially implemented` | `Integration required` | `Not present` | `Not applicable`

| Capability Area | Claude-Office | Agent Flow | FixMyStreet | Sahana Eden | LokSuno (Current) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Citizen / Public Auth & Session** | Not applicable (local tool + UI/LAN tokens) | Not applicable (IDE / relay viewer) | Implemented (email token / password / OIDC / phone) | Implemented (RBAC, OAuth, consent, registration) | Implemented (Supabase Magic Link + FastAPI JWT) |
| **Citizen Grievance / Incident Intake** | Not applicable | Not applicable | Implemented (multi-step map + photo + category) | Implemented (`irs_ireport` + `req_req` needs) | Partially implemented (manual form; no map/photos) |
| **Map Picker & GPS Geolocation** | Not present | Not present | Implemented (OL2 pin drag + HTTPS `navigator.geolocation`) | Implemented (OL2/OL6 `gis_location` widget) | Integration required (DB schema ready; UI/API absent) |
| **Forward / Reverse Geocoding** | Not present | Not present | Implemented (Nominatim/Google/Bing/OS + Plus Codes) | Implemented (Nominatim/GeoNames/Google via `geopy`) | Not present |
| **Polygon Boundary Routing** | Not present | Not present | Implemented (external MapIt lookup) | Implemented (hierarchical L0–L5 + PostGIS) | Integration required (talukas seeded; `boundary` NULL) |
| **Nearby Duplicate / Incident Clustering** | Not present | Not present | Implemented (`problem_find_nearby` + `/around/nearby`) | Implemented (merge records + spatial proximity) | Integration required (`app.incidents` & GiST index exist) |
| **Photo Upload, EXIF Strip & Redaction** | Not present | Not present | Implemented (ImageMagick `strip`, `redact`, FileSystem/S3) | Implemented (`doc_image`, image crop widget) | Integration required (`grievance_attachments` metadata table only) |
| **Offline Draft Preservation** | Not present | Not present | Implemented (`idbKeyval` IndexedDB drafts) | Implemented (Sync / mobile / XForms) | Not present |
| **Working-Days SLA & Holiday Calendar** | Not present | Not present | Implemented (`WorkingDays.pm` weekend/holiday math) | Not present (schedules/tasks only) | Integration required (`department_sla_calendars` + `holiday_calendars` tables exist) |
| **Officer Triage, Moderation & Diff Audit** | Partially implemented (permission approve/deny flow) | Not present | Implemented (`Moderate.pm` snapshots + `admin_log`) | Implemented (hierarchical CRUD + `s3_audit`) | Integration required (`audit_events` + status history tables exist) |
| **Multi-Dimensional Filtering & Search** | Not present | Partially implemented (session/panel filters) | Implemented (GIN `to_tsvector` + category/state/ward) | Implemented (`core/filters/*` + URL query DSL) | Not present (basic citizen list only) |
| **Analytics Dashboards, Pivot & Export** | Partially implemented (Daily `/recap` & live meters) | Partially implemented (file attention + cost HUD) | Implemented (`/dashboard` stats + `Reporting.pm` CSV) | Implemented (`S3Report` pivot, `TimePlot`, CSV/XLSX/PDF/SHP) | Not present |
| **Workflow DAG / Timeline Replay** | Implemented (real-time status, chat log, today recap) | Implemented (`d3-force` Canvas DAG + Gantt timeline + replay) | Not present (flat timestamp updates) | Partially implemented (`TimePlot` event intervals) | Not present (`workflow_runs` / `execution_events` tables exist) |
| **Multi-Language i18n Enforcement** | Implemented (13 locales JSON + `hardcoded-strings.test.ts`) | Not present | Implemented (`gettext` `.po` translations) | Implemented (`web2py` `T()` translations) | Not present (English-only Phase 1) |
| **Automated Escalation / Incident State Machine** | Implemented (`incident.ts` threshold & recovery rules) | Not present | Not present | Implemented (SAFIRE dispatch / priority `PRIO1`–`PRION`) | Integration required (`critical_ack_due_at`, `incidents`, `outbox_events` exist) |

---

## 7. Reusable Code Inventory

| Target Pattern / Asset | Source Repository & File Path | License & Attribution Action | Reuse Classification | Notes for LokSuno |
| :--- | :--- | :--- | :--- | :--- |
| **Working-days & holiday calendar algorithm** | `fixmystreet/perllib/FixMyStreet/WorkingDays.pm` | **AGPL-3.0** — Port algorithm logic cleanly to Python rather than copying Perl source verbatim if avoiding AGPL viral obligation | **Algorithm / Pattern Reference** | Directly matches LokSuno's `app.department_sla_calendars` (`working_days`, `is_24x7_exempt`) and `app.holiday_calendars` (`MAHARASHTRA_STATE`). |
| **HTTPS Browser Geolocation wrapper** | `fixmystreet/web/js/geolocation.js` | **AGPL-3.0** — Standard Web Geolocation API usage; write native TypeScript hook | **Pattern Reference** | Cleanly handles permission denied (`code === 1`), unavailable (`code === 2`), timeout (`code === 3`), HTTPS check, and 6-decimal rounding. |
| **EXIF stripping & rectangle photo redaction flow** | `fixmystreet/perllib/FixMyStreet/ImageMagick.pm` | **AGPL-3.0** — Implement equivalently in Python via Pillow (`ImageOps.exif_transpose`, strip EXIF, draw redaction boxes) | **Workflow / Pattern Reference** | Essential citizen privacy safeguard before storing photos into Supabase Storage. |
| **Spherical / PostGIS `ST_DWithin` nearby lookup & 250 m / 1000 m dual-radius UX** | `fixmystreet/db/fixture-postgis.sql`, `web/js/duplicates.js` | **AGPL-3.0** — Use standard PostGIS `ST_DWithin` over LokSuno's existing `idx_grievance_locations_exact_point_gist` | **SQL / UX Pattern Reference** | Separates citizen "similar nearby report?" check (250 m) from officer incident-clustering radius (1000 m). |
| **Offline IndexedDB draft queue** | `fixmystreet/web/js/offline_draft.js` | **AGPL-3.0** — Write small TS `localStorage`/IndexedDB hook | **UX Pattern Reference** | Helpful for field uploads or flaky rural connectivity across Nanded talukas. |
| **Pure reducer + `{ state, effects }` separation & i18n catalog loader** | `Claude-Office/src/i18n.ts`, `shared/i18n.js`, `tests/hardcoded-strings.test.ts` | **MIT** (exclude Dunder Mifflin sprites/quotes per `NOTICE.md`) | **Directly Adaptable Code / Architecture** | Add English + Marathi (`mr`) + Hindi (`hi`) JSON catalogs using `t()` and hardcoded-string tests. |
| **Threshold incident escalation state machine** | `Claude-Office/src/incident.ts` | **MIT** | **Adaptable Pure TS Module** | Pure state machine easily adapted for SLA-breach surge / hotspot escalation banners on the officer dashboard. |
| **Approval / Triage state machine + optimistic locking (`resolved_elsewhere`)** | `Claude-Office/src/permissions.ts` | **MIT** | **Adaptable State Machine** | Maps cleanly onto officer/supervisor override or dispute-resolution cards with LokSuno's `grievances.version` optimistic locking. |
| **Exact-measurement Virtual List hook** | `agent-flow/web/hooks/use-virtual-list.ts` | **Apache-2.0** (respect `TRADEMARK.md`, omit branding/logos) | **Directly Reusable React Hook** | Ideal for long `My Grievances`, audit logs, and officer triage queues without fixed-height bugs. |
| **Canvas camera pan/zoom/autofit + keyboard shortcuts** | `agent-flow/web/hooks/use-canvas-camera.ts`, `use-keyboard-shortcuts.ts` | **Apache-2.0** (respect `TRADEMARK.md`) | **Directly Reusable React Hooks** | Fits future workflow/audit DAG or geospatial/cluster canvas views. |
| **String/log sanitizer** | `agent-flow/scripts/telemetry/sanitize.ts` | **Apache-2.0** | **Directly Reusable Utility** | Strips control characters (`0x00-0x1F`, `0x7F`), backslashes, and quotes and clamps lengths for audit logs/JSON payloads. |
| **Timeline model formatter & Canvas Gantt panel** | `agent-flow/web/lib/timeline-models.ts`, `timeline-panel.tsx` | **Apache-2.0** (re-theme from dark glass to LokSuno white/navy) | **Adaptable UI Component** | Visualizes grievance lifecycle / SLA stage durations (`SUBMITTED → TRIAGED → ASSIGNED → IN_PROGRESS → RESOLVED`) and audit step durations. |
| **Structured Filter / Pivot / Export architecture** | `eden/modules/core/filters/*`, `methods/report.py`, `methods/summary.py`, `methods/anonymize.py`, `aaa/consent.py` | **MIT** | **Architecture / Domain Reference** | Re-implement as FastAPI query builders + React summary tabs (List + Map + Breakdown Chart + CSV/PDF export). |

---

## 8. LokSuno Integration Opportunities (Non-AI, Conventional Platform)

All opportunities below map directly onto LokSuno's existing schema (`supabase/migrations/20261127000100`–`000800`) without requiring AI/LLM inference:

1. **Opt-In Browser GPS Capture + Interactive OpenStreetMap Pin Picker (`app.grievance_locations`)**
   - *Schema alignment:* Populates `exact_point`, `accuracy_metres`, `location_source = 'BROWSER_GPS_CONFIRMED'`, `consent_granted_at`, `captured_at`, and `confirmed_by_citizen_at`, directly satisfying `chk_gps_requires_consent_and_confirmation`. Falls back cleanly to `LOCALITY_FALLBACK` + taluka dropdown when GPS is declined.
   - *Reference:* FixMyStreet `geolocation.js` + `map-OpenLayers.js` (implemented in LokSuno with modern **Leaflet** or **MapLibre GL** + OpenStreetMap tiles).
2. **Forward/Reverse Address Lookup & Plus Code Parsing**
   - *Schema alignment:* Enriches `locality_text`, `landmark_text`, and `address_summary` during manual entry; supports rural/unaddressed spots via Open Location Code (Plus Codes) as seen in `FixMyStreet/App/Controller/Location.pm`.
3. **Deterministic Spatial & Category Duplicate Warning (`app.incidents` / `app.incident_grievance_links`)**
   - *Schema alignment:* Uses `idx_grievance_locations_exact_point_gist` (`ST_DWithin` within 250 m for citizens, 1000 m for officers) + matching `category_id` to warn citizens of existing nearby open grievances or allow officers to link grievances to an `app.incidents` cluster (`LINKED`) without merging or hiding citizen records.
4. **Citizen Photo Evidence Pipeline (`app.grievance_attachments` + Supabase Storage)**
   - *Schema alignment:* Activates the deferred Storage upload for `app.grievance_attachments` (currently metadata-only), adopting FixMyStreet's `ImageMagick.pm` security baseline: strip EXIF GPS/camera headers on upload, generate safe thumbnails, check magic bytes (`PhotoStorage.pm`), and optionally offer client/officer face-or-plate black-box redaction before any broader sharing.
5. **Working-Day SLA Engine & Breach Monitoring (`app.department_sla_calendars`, `app.holiday_calendars`, `app.grievances.sla_due_at`)**
   - *Schema alignment:* Port FixMyStreet's `WorkingDays.pm` logic to Python to compute `sla_due_at` and `critical_ack_due_at` using `department_sla_calendars` (respecting `working_days` & `is_24x7_exempt`) and `MAHARASHTRA_STATE` entries in `holiday_calendars`.
6. **Officer Triage, Status Transitions, Internal Notes & Field Moderation (`app.grievance_status_history`, `app.audit_events`)**
   - *Schema alignment:* FastAPI officer/supervisor endpoints enforcing status state transitions, `version` optimistic concurrency checks, field-edit diffs (`Moderate.pm`), and immutable `audit_events` writes.
7. **Multi-View Analytics & Exports (List + Map + Chart + CSV/PDF)**
   - *Schema alignment:* Adapt Sahana Eden's `S3Summary` + FixMyStreet's `Reporting.pm` CSV exporter (`department`, `jurisdiction_id`, `category`, `status`, date range filters across live grievances and the 800 `historical_grievances`), rendered in LokSuno's clean white/navy palette using SVG/Canvas charts or Recharts.
8. **Multilingual Citizen Interface (English, Marathi, Hindi)**
   - *Reference:* Adopt `Claude-Office`'s lightweight JSON catalog + `t()` helper + CI hardcoded-string test (`src/i18n.ts`, `tests/hardcoded-strings.test.ts`), critical for Nanded civic adoption.

---

## 9. Dependencies & External-Service Costs

| Capability / Library | Used By | License / Tier | Free vs Paid / Quota Details | Recommended Path for LokSuno |
| :--- | :--- | :--- | :--- | :--- |
| **Leaflet** or **MapLibre GL JS** (modern alternatives to OL2) | *Recommended replacement for OL2 in FixMyStreet/Eden* | BSD-2 / BSD-3 | **Free & open-source** npm package (`0` licensing cost) | Use `leaflet` (+ `@types/leaflet`) or `maplibre-gl` in React 19 instead of porting legacy OpenLayers 2 (`map-OpenLayers.js`) or jQuery UI. |
| **OpenStreetMap Raster Tiles (`tile.openstreetmap.org`)** | FixMyStreet (`OSM.pm`), Eden (`LayerOSM`) | ODbL / OSM Foundation | **Free**, subject to strict OSM Tile Usage Policy (heavy traffic/production apps get throttled; requires valid `User-Agent`/`Referer` & attribution) | Acceptable for prototype/low volume; for production, use OSM vector tiles / self-hosted Protomaps (`PMTiles`) on Supabase Storage/CDN or MapTiler/Stadia free tier. |
| **Nominatim Geocoding (`nominatim.openstreetmap.org`)** | FixMyStreet (`Geocode/OSM.pm`), Eden (`gis/base.py`) | ODbL | **Free**, strictly capped at **max 1 request/second** public fair-use, no autocomplete/bulk scraping, requires caching (`GEO_CACHE`) + custom `User-Agent` | Server-side FastAPI proxy with DB/Redis cache + rate limiter; never call public Nominatim directly from high-frequency keystroke autocomplete. |
| **Google Maps / Geocoding / StreetView APIs** | FixMyStreet (`Geocode/Google.pm`, `Map/Google.pm`), Eden (`LayerGoogle`) | Commercial / Proprietary | **Requires `GOOGLE_MAPS_API_KEY` + billing account**; per-request metered pricing beyond monthly credit | **Avoid for now** to prevent paid API lock-in and unexpected billing. |
| **Bing Maps / VirtualEarth & UK Ordnance Survey APIs** | FixMyStreet (`Bing.pm`, `OS/API.pm`, `OSPlaces.pm`), Eden (`LayerBing`) | Commercial / UK-specific | **Requires paid API keys / UK licensing** (`BING_MAPS_API_KEY`, OS API key); Bing Maps for Enterprise is deprecating/restricting new free keys; OS is UK-only | **Do not adopt** (`OS` is UK-only; Bing is proprietary/deprecated). |
| **GeoNames** | Eden (`gis/base.py`) | Creative Commons / Freemium | Requires registered `username`, daily/hourly credit limits on free tier | Optional secondary gazetteer only if Nominatim + LGD dataset proves insufficient. |
| **MapIt (Point-in-polygon service)** | FixMyStreet (`MapIt.pm`) | Open source / Hosted paid service by mySociety | Public UK API is UK-only; global/India requires **self-hosting Django + PostGIS MapIt** | **Unnecessary** — LokSuno already runs **Supabase PostGIS (`3.3.7`)** directly inside PostgreSQL (`ST_Contains(boundary::geometry, exact_point::geometry)`). |
| **`d3-force`** | Agent Flow (`web/package.json`) | ISC | **Free & open-source**, lightweight pure layout math | Zero cost if adopted later for workflow/execution DAGs. |
| **Pillow / `pypdf` or WeasyPrint** | Python replacements for FixMyStreet `ImageMagick` & Eden `PDF`/`XLSX` | Open source (MIT/BSD) | **Free** Python libraries (avoids native ImageMagick CVE surface if pure Pillow suffices) | Use `Pillow` in `backend/` for image validation, resize, EXIF strip, and redaction. |
| **Supabase Storage / Hosted Tiers** | LokSuno existing backend | Commercial SaaS | Supabase Free tier includes 1 GB Storage & limited bandwidth/auth email rate (2 emails/hr default SMTP, already observed during M1 testing); Pro plan incurs monthly base + overage fees | Enforce strict upload size caps (e.g., max 2–5 MB compressed WebP/JPEG per grievance), max attachments per grievance, and custom SMTP before public launch. |

---

## 10. Security & Privacy Implications

Integrating features from these repositories into LokSuno must preserve LokSuno's strict RLS, citizen isolation, and PII-minimization model:

1. **EXIF GPS & Camera Fingerprinting Leaks (`FixMyStreet/ImageMagick.pm`):** Citizen smartphone photos routinely embed exact home GPS coordinates, device serial/model, and timestamps in EXIF headers—even if the citizen chose `LOCALITY_FALLBACK` or `identity_hiding`. LokSuno **must strip EXIF metadata server-side** (`ImageOps.exif_transpose` + re-encode without EXIF) before storing or serving attachments, and support bounding-box face/vehicle-plate redaction (`redact()`) for public/multi-agency views.
2. **Coordinate Precision & Sensitive Grievance Protection (`app.grievances.is_sensitive`, `identity_hiding`):**
   - Exact coordinates (`exact_point`) must **never be returned on public or unauthenticated endpoints** or when `is_sensitive = true` / `identity_hiding = true` without explicit authorization; expose only `broad_taluka` / `broad_locality` to non-privileged views.
   - Retain LokSuno's existing SQL constraint `chk_gps_requires_consent_and_confirmation` and borrow Eden's explicit consent audit trail (`modules/core/aaa/consent.py`) + FixMyStreet's HTTPS-only `navigator.geolocation` guard (`geolocation.js`).
3. **Server-Side Geocoding Proxy vs IP/PII Leakage (`FixMyStreet/Geocode/OSM.pm`):** Calling third-party geocoders directly from citizen browsers leaks user IP addresses and queried street addresses to external providers. Route forward/reverse geocoding through a FastAPI endpoint with strict validation, rate limiting, and non-PII response caching.
4. **File Upload & Path Traversal Hardening (`FixMyStreet/PhotoStorage.pm`, `Claude-Office/server/transcript.js`):** Validate image magic bytes (JPEG/PNG/WebP), reject SVGs/active HTML content in attachments, enforce per-user upload quotas, and key object paths strictly by server-generated UUIDs/SHA digests rather than user filenames.
5. **Cross-Tenant Data Isolation & Anonymization (`eden/modules/core/methods/anonymize.py`, `Claude-Office/server/chat-db.js`):** Never mix operational citizen records, internal officer notes, or `sensitive` flags into shared public exports (`Reporting.pm` / `S3Report`). Ensure analytics/CSV exports execute through role-verified queries or anonymized aggregates, and apply `sanitizeString`-style control-character stripping (`agent-flow/scripts/telemetry/sanitize.ts`) on all logged telemetry/audit fields.
6. **Public Map/Duplicate Enumeration Risk:** FixMyStreet exposes public `/around/nearby` pins by default. In LokSuno, showing exact pins of other citizens' grievances could leak domestic disputes, harassment, or whistleblowing locations (`is_sensitive`). Only aggregate cluster counts or non-sensitive public infrastructure categories (`roads`, `water`, `sanitation`, `electricity`) should appear in citizen nearby-duplicate prompts, while internal staff triage honors department + jurisdiction scoping.

---

## 11. Deferred AI Opportunities

> [!IMPORTANT]
> **Strictly Out of Scope for Current Approval Cycle:** Every item below corresponds to AI, LLM, speech, RAG, or agentic workflow capabilities that are **explicitly deferred** in LokSuno and must not be implemented without a separate phase approval.

| Opportunity | Inspired By | LokSuno Target Layer (Currently Unused) | What It Would Enable Later |
| :--- | :--- | :--- | :--- |
| **Live Agent Operations & DAG Graph Visualizer** | `agent-flow` (`canvas.tsx`, `use-agent-simulation.ts`, `d3-force`, `use-canvas-camera.ts`) | `frontend/src/features/agent-operations/{workflow-graph,execution-timeline,replay-studio}` + `app.workflow_runs` | Real-time & replayable directed graph showing intake classification, policy evaluation, routing, and escalation agent runs. |
| **Execution Timeline & Token/Tool Audit Replay** | `agent-flow` (`timeline-panel.tsx`, `file-attention-panel.tsx`) + `Claude-Office` (`inspector.ts`, `meters.ts`) | `app.execution_events`, `app.workflow_jobs` | Deterministic step-by-step replay of why an AI triage decision occurred, latency/token cost breakdown, and referenced case/policy documents. |
| **Human-in-the-Loop Policy & Override Approval Queue** | `Claude-Office` (`permissions.ts` / `server/permissions.js` pending + resolved state machine) | `app.policy_decisions`, `app.ai_assessments`, `frontend/src/features/officer-dashboard` | Officers approve, edit, or reject high-impact AI routing/escalation proposals before any `app.grievances` mutation commits, with conflict detection (`resolved_elsewhere` / `version`). |
| **Vector Similarity Duplicate & Incident Clustering** | `pgvector` + `fixmystreet/duplicates.js` | `extensions.vector (0.8.2)`, `app.grievance_embeddings`, `app.incidents` | Combines PostGIS spatial proximity (`ST_DWithin`) with semantic text embeddings to flag duplicate complaints written in English, Marathi, or Hindi. |
| **Multilingual Speech-to-Text & Auto-Classification** | `backend/app/integrations/{llm,speech}` | `app.grievance_intake_channels`, `app.ai_assessments` | Voice/text intake normalization, confidence scoring, and suggested department/category routing. |

---

## 12. Recommended Feature Shortlist for User Approval

The options below exclude all Deferred AI features and are grouped by engineering effort so you can choose what enters LokSuno Phase 2:

### Group A — Directly Reusable / Low-Friction Patterns (High Value, Fast to Adopt)
1. **Multilingual i18n Catalog (`en`, `mr`, `hi`) + Hardcoded-String CI Check**
   - *Source pattern:* `Claude-Office/src/i18n.ts` & `tests/hardcoded-strings.test.ts` (MIT).
   - *Trade-off:* Very low complexity (~1–2 days); immediately improves citizen accessibility across Nanded district without touching backend tables or external services.
2. **Exact-Measurement Virtual List & Audit Sanitizer Utilities**
   - *Source code:* `agent-flow/web/hooks/use-virtual-list.ts` & `scripts/telemetry/sanitize.ts` (Apache-2.0, strip branding).
   - *Trade-off:* Clean React hooks/utilities ready for large grievance/audit lists with zero visual dependencies.
3. **Working-Day & Maharashtra Public-Holiday SLA Calculator (`department_sla_calendars` + `holiday_calendars`)**
   - *Source pattern:* `FixMyStreet/WorkingDays.pm` ported cleanly to Python (~2 days).
   - *Trade-off:* Pure deterministic domain logic; activates `sla_due_at` & `critical_ack_due_at` already present in `app.grievances`.

### Group B — Requiring Integration with Existing LokSuno Schema & Backend
4. **Opt-In Browser GPS Capture + Interactive Map Pin Picker (Leaflet + OSM) + Plus Code Support**
   - *Source pattern:* `FixMyStreet/geolocation.js` + `map-OpenLayers.js` + `Location.pm` (`Geo::OLC`), wired to `app.grievance_locations` (`BROWSER_GPS_CONFIRMED` / `LOCALITY_FALLBACK` + consent timestamps).
   - *Trade-off:* High citizen impact; requires adding `leaflet` (`BSD-2`) and honoring OSM attribution/Nominatim caching rules; gracefully supports fallback when GPS is denied or taluka boundaries remain `NULL`.
5. **Citizen Photo Evidence Upload with Server-Side EXIF Stripping**
   - *Source pattern:* `FixMyStreet/PhotoStorage.pm` + `ImageMagick.pm` (`strip()` / magic-byte checks), implemented with Python `Pillow` + Supabase Storage + existing `app.grievance_attachments` table.
   - *Trade-off:* High civic credibility & triage value; introduces storage quota management and strict EXIF/size validation requirements.
6. **Non-AI Spatial + Category Nearby Duplicate Warning (`ST_DWithin`)**
   - *Source pattern:* `FixMyStreet/fixture-postgis.sql` + `web/js/duplicates.js` wired to `idx_grievance_locations_exact_point_gist` & `app.incidents` / `incident_grievance_links`.
   - *Trade-off:* Reduces duplicate clutter cleanly on public infrastructure categories once coordinates exist, but **must exclude `is_sensitive` grievances** to prevent location privacy leaks.

### Group C — Requiring New Implementation (Officer / Operations Expansion)
7. **Officer & Supervisor Triage Portal + Immutable Field Moderation & Audit Trail**
   - *Source patterns:* `FixMyStreet/Moderate.pm` + `Eden/s3aaa` RBAC + `Claude-Office/incident.ts` threshold alerts.
   - *Trade-off:* Essential next product milestone to turn citizen submissions into closed-loop redressal; requires role provisioning (`OFFICER`, `SUPERVISOR`, `ADMIN`), department/jurisdiction RLS policies, and new `/officer/*` FastAPI + React routes.
8. **Filtered Analytics Summary & CSV/PDF Reporting (Live + 800 Historical Grievances)**
   - *Source patterns:* `Eden/S3Summary` + `Core/Filters` + `FixMyStreet/Reporting.pm`.
   - *Trade-off:* Leverages the 800 imported HackFusion historical records alongside live data for department workload & bottleneck visibility; requires new aggregation endpoints and restrained white/navy chart components.
9. **Official Administrative Boundary GeoJSON Import (`app.jurisdictions.boundary`)**
   - *Source pattern:* `Eden/gis_location` + PostGIS `ST_Contains`.
   - *Trade-off:* Unlocks automated point-in-polygon taluka/ward assignment without external MapIt hosting, **contingent on obtaining verified Maharashtra/Nanded official boundary polygons** (never synthesized).

---

*End of research report.*
