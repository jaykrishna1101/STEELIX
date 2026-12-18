# LokSuno G8 — Reference Repository Reuse Matrix

**Milestone:** LS-208 (G8) — Radius-Based Grievance Search  
**Branch:** `feat/G8-radius-based-search`  
**Permission Basis:** Written permission confirmed by the relevant repository owners within the HackFusion project scope. Applicable licence notices and scope restrictions are preserved below.

---

## 1. Reused Reference Implementations

| Original Repository | Licence & Notice | Exact Source File | Original Function / Component | Adapted Destination File | Reuse Classification | What Was Reused / Adapted | Excluded / Rewritten Parts |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **FixMyStreet** (`mysociety/fixmystreet`) | GNU Affero GPL v3 (`LICENSE.txt`, Copyright (c) UK Citizens Online Democracy; written owner permission) | `fixmystreet/db/fixture-postgis.sql` | `ST_SetSRID(ST_Point(longitude, latitude), 4326)::geography`, `ST_DWithin(...)`, `problem_location_gist_idx` | `backend/app/services/citizen_service.py` (`search_citizen_grievances_within_radius`), indexed by `idx_grievance_locations_point_gist` | **Reused & Adapted (Direct SQL Spatial Pattern)** | Adapted PostGIS `ST_DWithin` geography point filter (`EPSG:4326`, radius in metres) backed by partial GiST index (`exact_point IS NOT NULL`) with `(longitude, latitude)` axis order | Replaced public `non_public = 'f'` filter with strict citizen ownership (`g.citizen_user_id = %s` + PostgreSQL RLS), plus `is_sensitive = false`, `identity_hiding = false`, and `BROWSER_GPS_CONFIRMED` |
| **FixMyStreet** (`mysociety/fixmystreet`) | GNU Affero GPL v3 (`LICENSE.txt`; written owner permission) | `fixmystreet/db/schema_0033-speed-up-nearby.sql` | `problem_find_nearby` | `backend/app/services/citizen_service.py` | **Studied & Superseded by PostGIS** | Preserved great-circle metre distance return + index-first bounding filter concept (`ST_DWithin` before `ST_Distance`) | Did not copy spherical trigonometry SQL approximation (`R_e() * acos(...)`); used exact PostGIS `ST_DWithin` + `ST_Distance` on `extensions.geography(Point, 4326)` |
| **FixMyStreet** (`mysociety/fixmystreet`) | GNU Affero GPL v3 (`LICENSE.txt`; written owner permission) | `fixmystreet/perllib/FixMyStreet/App/Controller/Around.pm` | `index`, `determine_location_from_coords`, `map_features` | `backend/app/api/v1/citizen.py`, `backend/app/schemas/citizen.py`, `frontend/src/features/location/RadiusSearchPanel.tsx` | **Pattern Adapted** | Adapted coordinate-based radius lookup workflow, distance-sorted result presentation, and explicit center adjustment | Rewrote Catalyst/Perl handlers as parameterised FastAPI + Pydantic v2 endpoints with preset radius allowlists and React 19 / TypeScript UI |
| **FixMyStreet** (`mysociety/fixmystreet`) | GNU Affero GPL v3 (`LICENSE.txt`; written owner permission) | `fixmystreet/web/js/duplicates.js` | `refresh_duplicate_list`, `render_duplicate_list` | None (excluded from citizen workflow) | **Inspected & Excluded (Out of Scope)** | Inspected overlay pin isolation pattern alongside existing map markers | Explicitly excluded duplicate-warning and public nearby report alert workflows per G8 Section 11 |
| **Sahana Eden** (`sahana/eden`) | MIT (`LICENSE`, Copyright (c) 2009–2026 Sahana Software Foundation) | `eden/modules/core/gis/base.py` | `get_features_in_radius`, `get_bounds_from_radius` | `backend/app/services/citizen_service.py`, `frontend/src/features/location/radius-search-utils.ts` | **Reused & Adapted** | Adapted parameterised PostGIS `ST_DWithin(POINT(lon lat), geom, radius)` index-aware filtering, WGS84 range validation, and metre/km formatting | Did not copy `psycopg2` string `%` interpolation (`mogrify`); used `psycopg` bound `%s` parameters and strict geography(Point, 4326) rather than raw degree approximations |
| **Sahana Eden** (`sahana/eden`) | MIT (`LICENSE`, Copyright (c) 2009–2026 Sahana Software Foundation) | `eden/modules/s3db/gis.py` | Spatial layer & `radius` configuration field conventions | `frontend/src/components/LocationMapPicker.tsx`, `frontend/src/types/citizen.ts` | **Pattern Adapted** | Integrated search radius `<Circle>` overlay and matched markers directly into the unified G1/G5/G6 `LocationMapPicker` map component | Zero jQuery or web2py dependencies imported; preserved React-Leaflet declarative overlays and G1 explicit GPS consent |

---

## 2. Privacy & Scope Compliance
- Every G8 radius query derives `citizen.user_id` exclusively from verified Supabase JWT authentication and runs under PostgreSQL RLS (`open_rls_transaction`).
- Cross-citizen records, sensitive/identity-hidden complaints, manual locality-fallback records, and `NULL` coordinates are strictly excluded.
- No duplicate-warning or public discovery workflows were introduced.
