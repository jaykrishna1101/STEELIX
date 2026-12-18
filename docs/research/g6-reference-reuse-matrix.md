# LokSuno G6 — Reference Repository Reuse Matrix

**Milestone:** LS-206 (G6) — Geographical Heatmaps & Grievance Clustering  
**Branch:** `feat/G6-geo-heatmaps-clustering`  
**Permission Basis:** Written permission confirmed by the relevant repository owners within the HackFusion project scope. Applicable licence notices and scope restrictions are preserved below.

---

## 1. Reused Reference Implementations

| Original Repository | Licence & Notice | Exact Source File | Original Function / Component | Adapted Destination File | What Was Reused | What Was Rewritten | New Dependencies |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Sahana Eden** (`sahana/eden`) | MIT (`LICENSE`, Copyright (c) 2009–2026 Sahana Software Foundation) | `eden/modules/core/gis/layers.py`, `eden/static/scripts/S3/s3.gis.js` | `CLUSTER_DISTANCE`, `CLUSTER_THRESHOLD = 2`, `setup_clustering`, `search_layer_loadend` (`recluster` on map change) | `frontend/src/features/location/marker-clustering.ts`, `frontend/src/components/LocationMapPicker.tsx` | Pixel-distance clustering thresholds (`threshold >= 2`), cluster visual color/badge distinction, and dynamic re-clustering on map zoom/viewport change | Rewrote OpenLayers 2 `AttributeCluster` strategy in strict TypeScript using EPSG:3857 Web Mercator pixel projection (`clusterGrievanceMarkers`), React-Leaflet `useMapEvents` (`zoomend`/`moveend`), and `fitBounds` click-to-zoom; zero jQuery/OL2 | None |
| **Sahana Eden** (`sahana/eden`) | MIT (`LICENSE`, Copyright (c) 2009–2026 Sahana Software Foundation) | `eden/modules/s3db/gis.py`, `eden/modules/core/gis/layers.py` | `GISLayerEntityModel` (`gis_layer_config`), `Layer.SubLayer.setup_folder_and_visibility` | `frontend/src/features/location/map-layers.ts`, `frontend/src/components/MapLayerControl.tsx`, `backend/app/schemas/citizen.py` | Extending the unified layer catalog with `grievance_clusters`, `grievance_heatmap`, and policy-gated `shared_grievance_heatmap` using uniform availability/visibility metadata | Added TypeScript/Pydantic schema fields for server-side privacy thresholds, suppressed-record counts, and category filter state | None |
| **FixMyStreet** (`mysociety/fixmystreet`) | GNU Affero GPL v3 (`LICENSE.txt`, Copyright (c) UK Citizens Online Democracy; reused with confirmed written owner permission) | `fixmystreet/db/fixture-postgis.sql`, `fixmystreet/perllib/FixMyStreet/App/Controller/Around.pm` | `ST_SetSRID(ST_Point(lon, lat), 4326)::geography`, `problem_location_gist_idx`, `determine_location_from_bbox` | `backend/app/services/citizen_service.py` (`get_citizen_heatmap`), `frontend/src/features/location/marker-clustering.ts` (`isWithinViewportBounds`) | PostGIS `EPSG:4326` geography spatial patterns backed by GiST index (`idx_grievance_locations_point_gist`) and viewport bounding-box filtering | Built server-side PostGIS `ST_SnapToGrid` aggregation (`HAVING` / threshold suppression, `is_sensitive = false`, `identity_hiding = false`) instead of nearby-report radius lookups (`ST_DWithin` / G8 excluded) | None |
| **FixMyStreet** (`mysociety/fixmystreet`) | GNU Affero GPL v3 (`LICENSE.txt`; written owner permission) | `fixmystreet/web/js/duplicates.js` | Nearby marker layer visibility scoping & desktop/mobile responsiveness | `frontend/src/components/LocationMapPicker.tsx` | Non-destructive visual overlay separation from editable complaint marker and mobile-safe layout controls | Did NOT import duplicate-detection or nearby-complaint radius logic (explicitly excluded by G6 scope boundary) | None |

---

## 2. Privacy & Scope Notes

- No client-side raw coordinate aggregation for shared cross-citizen heatmaps: all citizen density heatmaps are computed server-side in PostgreSQL/PostGIS (`ST_SnapToGrid`) over the authenticated citizen's own non-sensitive confirmed GPS submissions with configurable low-density suppression (`min_cell_threshold = 2` default).
- Cross-citizen shared heatmaps (`shared_grievance_heatmap`) remain fail-closed (`available: false`, `CROSS_CITIZEN_AGGREGATION_NOT_AUTHORISED`) until an approved public-visibility policy and migration are enacted.
