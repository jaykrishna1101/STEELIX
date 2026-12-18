# G10 — Reference & Reuse Matrix

| Component / Pattern | Reused From | Purpose in G10 |
|---|---|---|
| Leaflet `MapContainer`, `GeoJSON`, `Popup`, `TileLayer` | `frontend/src/components/LocationMapPicker.tsx` (G1/G5/G6/G9) | Render jurisdiction-level choropleth polygons and popups without duplicating map infrastructure |
| `open_rls_transaction` & `get_current_citizen` | `backend/app/core/database.py`, `backend/app/core/auth.py` | Authenticated RLS DB access |
| `app.staff_assignments` scope model | `supabase/migrations/20261127000400_app_users_and_staff.sql` | Enforce officer/supervisor/admin department and jurisdiction scope |
| G6 $k = 5$ suppression & sensitive exclusion | `backend/app/services/citizen_service.py` (G6) | Exclude `is_sensitive`/`identity_hiding` records and suppress counts `< 5` |
| `ServiceAreaLegendItem` / `DEFAULT_LEGEND` style | `backend/app/schemas/service_area.py` (G9) | Consistent map legend structure and color scale |
