# G10 — Time-based Geographic Views Architecture

**Feature ID:** G10  
**Branch:** `feat/G10-time-based-geographic-views`  
**Base Branch:** `feat/G9-department-service-area-visualization` (`4ce9f89c5c28b4c8002f0b078b710bb61d89b655`)

## 1. Purpose
Provide a privacy-safe spatial-temporal analytics view that allows authorised officers and supervisors to explore grievance distribution across jurisdictions over time (`daily`, `weekly`, `monthly` in `Asia/Kolkata`) and compare selected time periods on the existing LokSuno Leaflet map stack.

## 2. Source-Data Limitations & Boundary Provenance
1. **Jurisdiction-Level Aggregation Only:**
   - `app.historical_grievances` (`SYNTHETIC_DEMO`) contains `jurisdiction_id` and `broad_location_taluka`/`broad_location_locality`, with **no** point coordinates.
   - `app.grievances` (`LIVE_OPERATIONAL`) links to `app.jurisdictions` via `jurisdiction_id`; raw `grievance_locations.exact_point` coordinates are **never** queried or emitted in G10.
2. **Boundary Availability:**
   - `app.jurisdictions.boundary` (`geography(MultiPolygon, 4326) NULL`) may be `NULL` if OSM/official boundaries have not been imported.
   - G10 **never** fabricates point coordinates or polygons for jurisdictions with `boundary IS NULL`. Instead, it marks those jurisdictions as `boundary_available: false` and surfaces an explicit unavailable-boundary summary.
3. **Live vs. Synthetic Separation:**
   - `LIVE_OPERATIONAL` (`app.grievances`) and `SYNTHETIC_DEMO` (`app.historical_grievances`) are queried in strictly separated paths and labelled with explicit `source_provenance`. They are never merged into a single unlabelled count.

## 3. Date & Timezone Semantics (`Asia/Kolkata`)
- **Live operational records:** `date_trunc(<grain>, timezone('Asia/Kolkata', g.created_at))::date` filtered against validated `date_from`..`date_to` in `Asia/Kolkata`.
- **Synthetic historical records:** `date_trunc(<grain>, hg.submission_date::timestamp)::date` filtered against `date_from`..`date_to`.
- **Supported grains:** `daily` (`day`), `weekly` (`week`), `monthly` (`month`).
- Invalid or inverted date ranges (`date_from > date_to`, or > 366 days for `daily`) return `422`.

## 4. Privacy & Authorization Rules
- **Authorisation:** Requires an active `app.staff_assignments` row (`is_active = true`, role in `'officer'`, `'supervisor'`, `'admin'`). Citizens and inactive staff receive `403`.
- **Scope Enforcement:** Officers/supervisors are scoped to their assigned `department_id` (and `jurisdiction_id` when set on the assignment); requesting another department or jurisdiction returns `403`. Admins have district-wide read scope.
- **Sensitive Exclusion:** `is_sensitive = true` / `sensitive = true` and `identity_hiding = true` grievances are excluded before aggregation.
- **k = 5 Suppression:** Jurisdiction-period counts with `1 <= count < 5` are suppressed (`count = null`, `suppressed = true`) to prevent small-area re-identification.

## 5. API Contract
- `GET /api/v1/map/temporal-views`
  - Query params: `grain` (`daily`|`weekly`|`monthly`), `data_source` (`LIVE_OPERATIONAL`|`SYNTHETIC_DEMO`), `date_from` (`YYYY-MM-DD`), `date_to` (`YYYY-MM-DD`), `department_id` (optional UUID), `jurisdiction_id` (optional UUID), `compare_period` (optional `YYYY-MM-DD` period key).
  - Returns `TemporalGeoViewResponse` with `periods`, `jurisdiction_aggregates`, `comparison_summary`, `missing_boundary_jurisdictions`, `legend`, and `source_provenance`.
