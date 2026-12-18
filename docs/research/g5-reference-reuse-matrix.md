# LokSuno G5 — Reference Repository Reuse Matrix

**Milestone:** LS-205 (G5) — Multiple Map Layers  
**Branch:** `feat/G5-multiple-map-layers`  
**Permission Basis:** Written permission confirmed by the relevant repository owners within the HackFusion project scope. Applicable licence notices and scope restrictions are preserved below.

---

## 1. Reused Reference Implementations

| Original Repository | Licence & Notice | Exact Source File | Original Function / Component | Adapted Destination File | What Was Reused | What Was Rewritten | New Dependencies |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Sahana Eden** (`sahana/eden`) | MIT (`LICENSE`, Copyright (c) 2009–2026 Sahana Software Foundation) | `eden/modules/core/gis/layers.py` | `Layer`, `LayerOSM`, `LayerFeature`, `LayerGeoJSON` (`as_dict` capability/permission filtering, base vs overlay distinction) | `frontend/src/features/location/map-layers.ts`, `backend/app/schemas/citizen.py` (`MapLayerMetadata`), `backend/app/services/citizen_service.py` (`get_citizen_map_layers`) | Structured layer catalog separating base raster layers, feature/point overlays, and GeoJSON boundary overlays; skipping or marking layers unavailable when required geometry/access is absent | Rewrote in TypeScript & FastAPI Pydantic DTOs; replaced web2py ACL/S3DAL queries with Supabase JWT + PostgreSQL RLS queries excluding sensitive/identity-hiding cases | Existing `react-leaflet`, `leaflet`, `pydantic` |
| **Sahana Eden** (`sahana/eden`) | MIT (`LICENSE`, Copyright (c) 2009–2026 Sahana Software Foundation) | `eden/modules/s3db/gis.py` | `GISLayerEntityModel` (`gis_layer_entity`, `gis_layer_config` fields: `id`, `name`, `description`, `enabled`/`available`, `visible`, `base`) | `frontend/src/features/location/map-layers.ts` (`MapLayerDefinition`, `INITIAL_MAP_LAYERS`) | Typed per-layer metadata schema capturing unique ID, display name/description, category/type, visibility state, availability flag, data source, and privacy restriction metadata | Adapted from SQLite/web2py DAL table definitions to declarative immutable TypeScript layer descriptors integrated with LokSuno's `en`/`hi`/`mr` `t()` catalog | None |
| **Sahana Eden** (`sahana/eden`) | MIT (`LICENSE`, Copyright (c) 2009–2026 Sahana Software Foundation) | `eden/static/scripts/S3/s3.gis.js`, `eden/static/scripts/S3/s3.ui.gis.js` | Layer visibility toggling (`setVisibility`), base-vs-overlay filtering (`isBaseLayer`), `addLayersOSM`, `addLayersGeoJSON`, feature popups (`addPopup`) | `frontend/src/components/MapLayerControl.tsx`, `frontend/src/components/LocationMapPicker.tsx` | Separating base layer from toggleable overlay layers, preserving base map attribution, toggling vector overlays cleanly without resetting map features, and rendering safe popups for point features | Replaced OpenLayers 2 / GeoExt tree panel & jQuery popup DOM strings with an accessible React 19 panel (`aria-expanded`, `Escape` handling, checkboxes, unavailable-layer guards) and React-Leaflet `<CircleMarker>`, `<Popup>`, `<GeoJSON>` | Existing `react-leaflet`, `leaflet` |
| **FixMyStreet** (`mysociety/fixmystreet`) | GNU Affero GPL v3 (`LICENSE.txt`, Copyright (c) UK Citizens Online Democracy; reused with confirmed written owner permission) | `fixmystreet/web/js/map-OpenLayers.js` | `fixmystreet.maps.set_map_state` / `get_map_state`, `markers_list`, `begin_report` layer interaction | `frontend/src/components/LocationMapPicker.tsx` (`MapViewportSync`, `handleResetView`, overlay markers alongside editable pin) | Recentering map viewport cleanly without losing active grievance marker state; separating submitted reference pins from the editable complaint pin | Rewritten cleanly in React-Leaflet hooks (`useMap`, `MapViewportSync`) without OpenLayers 2 (`ol`), jQuery, or BBOX polling strategies | Existing `react-leaflet`, `leaflet` |

---

## 2. Attribution & Scope Notes

- **No New Libraries Added:** Reuses existing G1 `leaflet`, `react-leaflet`, and `@types/leaflet` dependencies.
- **OSM Compliance Preserved:** `https://tile.openstreetmap.org/{z}/{x}/{y}.png` tiles and unobstructed `© OpenStreetMap contributors` attribution remain active from `frontend/src/features/location/map-config.ts`.
- **Database Integrity:** Seeded `app.jurisdictions.boundary` rows are `NULL`; unavailable administrative layers remain disabled with truthful unavailability messaging and zero synthetic polygons.
