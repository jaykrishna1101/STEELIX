# LokSuno G7 — Reference Repository Reuse Matrix

**Milestone:** LS-209 (G7) — Geographical Area Drawing & Selection  
**Branch:** `feat/G7-geographical-area-selection`  
**Permission Basis:** Written permission confirmed by the relevant repository owners within the HackFusion project scope. Applicable licence notices and scope restrictions are preserved below.

---

## 1. Reused Reference Implementations

| Original Repository | Licence & Notice | Exact Source File | Original Function / Component | Adapted Destination File | Reuse Classification | What Was Reused / Adapted | Excluded / Rewritten Parts |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Sahana Eden** (`sahana/eden`) | MIT (`LICENSE`, Copyright (c) 2009–2026 Sahana Software Foundation) | `eden/modules/core/gis/base.py` | `get_features_in_polygon`, `get_neighbours` (`st_intersects(wkt)`, BBOX optimisation, invalid polygon checks) | `backend/app/services/citizen_service.py` (`search_citizen_grievances_within_area`, `_validate_polygon_for_search`), `frontend/src/features/location/area-selection-utils.ts` | **Reused & Adapted** | Adapted polygon geometry validation (invalid / degenerate / self-intersecting checks), index-aware PostGIS containment (`ST_Covers` on `EPSG:4326` geography backed by `idx_grievance_locations_point_gist`), and bounded extent checks | Rewrote web2py/Shapely/WKT logic using native PostGIS (`ST_GeomFromGeoJSON`, `ST_IsValid`, `ST_Area`, `ST_Covers`), Pydantic GeoJSON DTOs, and pure-Python + TS segment-intersection validation |
| **Sahana Eden** (`sahana/eden`) | MIT (`LICENSE`, Copyright (c) 2009–2026 Sahana Software Foundation) | `eden/static/scripts/S3/s3.ui.gis.js` | `Polygon` / `MultiPolygon` default GeoJSON vector styling & `addLayersGeoJSON` | `frontend/src/features/location/AreaDrawController.tsx`, `frontend/src/components/LocationMapPicker.tsx` | **Pattern Adapted** | Reused GeoJSON `EPSG:4326` stroke/fill styling separation (`color` / `fillOpacity`) and layer-swap isolation alongside marker overlays | Replaced OpenLayers 6 + jQuery UI widget with React 19 `AreaDrawController` encapsulating `@geoman-io/leaflet-geoman-free` (MIT) |
| **Sahana Eden** (`sahana/eden`) | MIT (`LICENSE`, Copyright (c) 2009–2026 Sahana Software Foundation) | `eden/modules/core/gis/layers.py`, `eden/modules/s3db/gis.py` | Layer selector & Polygon geometry type descriptors | `frontend/src/features/location/RadiusSearchPanel.tsx`, `frontend/src/types/citizen.ts` | **Pattern Adapted** | Shared map instance hosting configurable overlays alongside single active temporary search shape controls | Preserved NULL taluka boundary transparency; no fabricated boundaries imported or saved |
| **FixMyStreet** (`mysociety/fixmystreet`) | GNU Affero GPL v3 (`LICENSE.txt`, Copyright (c) UK Citizens Online Democracy; written owner permission) | `fixmystreet/web/js/map-OpenLayers.js` | Interactive map mode arbitration & pointer/viewport state | `frontend/src/components/LocationMapPicker.tsx` (`MapInteractionWatcher`) | **Pattern Adapted** | Prevented conflicting click actions while draw/edit modes are active so polygon vertex placement does not displace point selection markers | Zero OpenLayers 2 or jQuery dependencies imported |
| **FixMyStreet** (`mysociety/fixmystreet`) | GNU Affero GPL v3 (`LICENSE.txt`; written owner permission) | `fixmystreet/perllib/FixMyStreet/App/Controller/Around.pm` | Coordinate search & result list projection | `backend/app/api/v1/citizen.py` (`search_citizen_grievances_by_area`), `frontend/src/features/location/RadiusSearchPanel.tsx` | **Pattern Adapted** | Adapted paginated search result projection linked to existing grievance details routes | Scoped strictly to verified JWT citizen ownership and excluded public cross-citizen reports |

---

## 2. Third-Party Free Package Used
- `@geoman-io/leaflet-geoman-free` (`2.20.8`, **MIT Licence**): Free polygon and rectangle drawing plus live vertex editing for Leaflet (`^1.9.4`). Only free-tier features (`pm.enableDraw('Polygon')`, `pm.enableDraw('Rectangle')`, `layer.pm.enable()`, `allowSelfIntersection: false`) are used; no Pro features or credentials are required.
