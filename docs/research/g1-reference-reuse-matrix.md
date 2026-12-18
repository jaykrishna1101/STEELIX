# LokSuno G1 — Reference Repository Reuse Matrix

**Milestone:** G1 — GPS Location Detection & Interactive Map Pin Picker  
**Branch:** `feat/G1-gps-map-picker`  
**Permission Basis:** Written permission confirmed by the relevant repository owners within the HackFusion project scope. Applicable licence notices and scope restrictions are preserved below.

---

## 1. Summary of Reused & Inspected Components

| Original Repository | Licence & Notice | Exact Source File | Original Function / Component | Adapted Destination File | What Was Reused | What Was Rewritten | New Dependencies |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **FixMyStreet** (`mysociety/fixmystreet`) | GNU Affero GPL v3 (`LICENSE.txt`, Copyright (c) UK Citizens Online Democracy; reused with confirmed written owner permission) | `web/js/geolocation.js` | `fixmystreet.geolocate` & HTTPS/capability guard | `frontend/src/features/location/useBrowserGeolocation.ts`, `frontend/src/features/location/location-service.ts` | Single-shot `navigator.geolocation.getCurrentPosition` options (`enableHighAccuracy: true`, `timeout: 10000`), error code `1/2/3/unknown` mapping, secure HTTPS/capability validation before invocation (never `watchPosition`) | Replaced raw DOM/global `translation_strings` mutation with a typed React 19 hook + `LocationAction` dispatch, added `localhost` dev check, `Permissions Policy` check, `maximumAge: 0`, explicit consent gate, and low-accuracy detection (`> 100 m`) | None (browser W3C Geolocation API) |
| **FixMyStreet** (`mysociety/fixmystreet`) | GNU Affero GPL v3 (`LICENSE.txt`; written owner permission) | `perllib/Utils.pm` | `Utils::truncate_coordinate` | `frontend/src/features/location/location-service.ts` (`truncateCoordinate`), `backend/app/schemas/citizen.py` (`GrievanceLocationInput`) | 6-decimal-place WGS84 coordinate rounding (`< 1 m` precision at equator) | Rewritten in TypeScript (`Math.round(v * 1_000_000) / 1_000_000`) and Python (`round(float(v), 6)`) with explicit `NaN`/`Infinity` and `[-90, 90]` / `[-180, 180]` range checks | None |
| **FixMyStreet** (`mysociety/fixmystreet`) | GNU Affero GPL v3 (`LICENSE.txt`; written owner permission) | `web/js/map-OpenLayers.js` | `fixmystreet.maps.begin_report`, `drag.onComplete`, `fixmystreet.maps.update_pin` | `frontend/src/components/LocationMapPicker.tsx` | Draggable pin (`dragend`), click-to-reposition pin (`click`), map re-centering, and immediate coordinate/confirmation state reset on move | Rewritten completely using React-Leaflet v5 + Leaflet (`<Marker draggable>`, `useMapEvents`, `<Circle>` accuracy radius); discarded jQuery and OpenLayers 2 (`ol`, UK BNG `EPSG:27700`) | `leaflet` (`^1.9.4`), `react-leaflet` (`^5.0.0`), `@types/leaflet` (`^1.9.23`) |
| **FixMyStreet** (`mysociety/fixmystreet`) | GNU Affero GPL v3 (`LICENSE.txt`; written owner permission) | `perllib/FixMyStreet/App/Controller/Location.pm` | `determine_location_from_coords` | `backend/app/schemas/citizen.py`, `backend/app/services/citizen_service.py` | Server-side lat/lon validation & truncation pipeline before persistence | Rewritten in FastAPI + Pydantic v2 + PostgreSQL/PostGIS (`ST_SetSRID(ST_MakePoint(lon, lat), 4326)` with server-derived consent/confirmation timestamps); omitted UK postcodes/GridRef/OLC lookups | Existing `pydantic`, `psycopg` |
| **FixMyStreet** (`mysociety/fixmystreet`) | GNU Affero GPL v3 (`LICENSE.txt`) | `perllib/FixMyStreet/Geocode/OSM.pm` | `reverse_geocode` (inspected only) | N/A (deferred to G2) | Inspected Nominatim abstraction for future G2 schema compatibility | Not implemented in G1 (reverse geocoding / address lookup excluded by G1 scope boundary) | None |
| **Sahana Eden** (`sahana/eden`) | MIT (`LICENSE`, Copyright (c) 2009–2026 Sahana Software Foundation) | `modules/core/gis/layers.py`, `static/scripts/S3/s3.ui.gis.js` | `Layer`, `addLayersOSM` | `frontend/src/features/location/map-config.ts` | Centralized tile provider config (`MapTileProviderConfig`), HTTPS OpenStreetMap URL, official OSM attribution, `maxZoom: 19`, and single-basemap separation from UI rendering | Adapted to TypeScript React-Leaflet config using official `https://tile.openstreetmap.org/{z}/{x}/{y}.png` HTTPS endpoint (`env`-overridable); discarded web2py/OpenLayers/jQuery widgets and multi-layer GeoJSON stacks | `leaflet`, `react-leaflet` |
| **Sahana Eden** (`sahana/eden`) | MIT (`LICENSE`, Copyright (c) 2009–2026 Sahana Software Foundation) | `modules/s3db/gis.py`, `modules/core/gis/base.py` | `GISLocationModel` (`lat`/`lon` + spatial `the_geom` + `L0..L5` hierarchy separation) | `backend/app/schemas/citizen.py`, `backend/app/services/citizen_service.py` | Separation of EPSG:4326 point geometry (`app.grievance_locations.exact_point`) from administrative hierarchy (`app.jurisdictions` taluka & `broad_locality`) | Mapped onto LokSuno's existing PostGIS + Supabase RLS schema without adding duplicate location tables | Existing PostgreSQL + PostGIS |
| **Claude-Office** (`W17ant/Claude-Office`) | MIT (`LICENSE`, Copyright (c) 2026 W17ANT) | `src/officeReducer.ts`, `src/permissions.ts` | `reduceOffice` & `reducePermissions` pure `(state, action) => state` transition pattern | `frontend/src/features/location/locationReducer.ts`, `frontend/src/features/location/location-types.ts` | Pure state machine separating consent prompt, permission acquisition, pin unconfirmed/confirmed transitions, and optimistic reset | Rewritten cleanly for geolocation consent, pin movement invalidating prior confirmation, and manual area fallback | None (`React.useReducer`) |
| **Agent Flow** (`patoles/agent-flow`) | MIT (`LICENSE`) | `web/components/*`, `web/hooks/*` | Canvas/DAG workflow visualizer (inspected only) | None (intentionally not reused) | Evaluated layout & hook organization only | Excluded: Canvas/DAG agent visualization is unrelated to citizen geospatial grievance map picking | None |

---

## 2. Attribution & Usage Policy Notes

- **OpenStreetMap Tile Usage Policy Compliance (`tile.openstreetmap.org`):**
  - Uses HTTPS endpoint `https://tile.openstreetmap.org/{z}/{x}/{y}.png` configured centrally in `frontend/src/features/location/map-config.ts`.
  - Displays visible `© OpenStreetMap contributors` attribution unobstructed by overlays.
  - Respects browser HTTP caching headers (`no-cache` headers and tile prefetching/bulk downloading are prohibited).
  - Preserves default browser `Referer` behaviour in `frontend/index.html` (no restrictive `Referrer-Policy: no-referrer`).
  - Sends zero personal data (citizen name, email, complaint text, or tracking reference) to tile servers.
- **Permission & Licence Preservation:**
  - FixMyStreet excerpts/adaptations preserve `GNU Affero General Public License v3` (`HackFusion-Reference-Audit/fixmystreet/LICENSE.txt`) and confirmed owner reuse permission within LokSuno's approved scope.
  - Sahana Eden and Claude-Office adaptations retain their MIT copyright notices above and in module docstrings.
