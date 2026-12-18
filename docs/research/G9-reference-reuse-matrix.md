# G9 — Reference & Reuse Matrix

| Component / Pattern | Reused From | Purpose in G9 |
|---|---|---|
| Leaflet `MapContainer`, `GeoJSON`, `Popup` | `frontend/src/components/LocationMapPicker.tsx` (G1/G5/G6) | Render verified service-area polygons with highlight styling and popups; no duplicate map stack |
| `MapLayerControl` panel & legend UI | `frontend/src/components/MapLayerControl.tsx` (G5/G6) | Host department selector, jurisdiction filter, provenance notice, legend, and unavailable state |
| `map-layers.ts` registry | `frontend/src/features/location/map-layers.ts` (G5) | Reuse `department_service_areas` layer definition and unavailable-reason mapping |
| `open_rls_transaction` & `get_current_citizen` | `backend/app/db/postgres.py`, `backend/app/core/security.py` | Authenticated, RLS-scoped read access without leaking citizen grievance locations |
| `CitizenMapLayersResponse` conventions | `backend/app/schemas/citizen.py`, `backend/app/services/citizen_service.py` | Consistent `GeoJSON` feature structure and explicit `unavailable_reason` semantics |
