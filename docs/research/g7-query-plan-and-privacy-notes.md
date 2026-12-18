# LokSuno G7 — PostGIS Query, Query-Plan Evidence & Boundary Separation Note

**Branch:** `feat/G7-geographical-area-selection`  
**Database Rule:** Temporary client-drawn shapes only. Zero schema migrations, zero live DB mutations, and `app.jurisdictions.boundary` (16 Nanded taluka boundaries) remains untouched (`NULL`).

---

## 1. Point-in-Area Semantics & Safety Controls

- **PostGIS Predicate (`ST_Covers`):** Evaluated on `extensions.geography(Point, 4326)` via:
  ```sql
  extensions.ST_Covers(
      extensions.ST_SetSRID(extensions.ST_GeomFromGeoJSON(%s), 4326)::extensions.geography,
      gl.exact_point
  )
  ```
  `ST_Covers` matches both interior points and points sitting cleanly on a polygon or rectangle boundary edge.
- **Validation & Ceiling Enforcement:**
  - Strict Pydantic `GeoJsonPolygonGeometry` accepts only GeoJSON `Polygon` with a single closed ring of `[longitude, latitude]` pairs within WGS84 ranges (`-180..180`, `-90..90`).
  - Client & backend reject self-intersecting rings, collinear/zero-area polygons, excessive vertices (`area_search_max_vertices = 100` default), and oversized footprints (`area_search_max_area_sq_km = 250.0` default, verified authoritatively via `ST_IsValid` and `ST_Area(...::geography) / 1000000.0`).
  - Strict read-only isolation: `app.jurisdictions`, `department_id`, and routing triggers are never queried or modified for temporary citizen search shapes.

---

## 2. Verified PostgreSQL Query-Plan Evidence

Executed inside `BEGIN READ ONLY` with `SET LOCAL ROLE authenticated` against `app.grievance_locations`:

```text
Index Scan using idx_grievance_locations_point_gist on grievance_locations gl
  Filter: ((ANY (grievance_id = (hashed SubPlan 6).col1))
           AND extensions.st_covers('0103000020E6100000...'::extensions.geography, exact_point))
  SubPlan 6
    -> Bitmap Heap Scan on grievances g
         ...
```

When `gl.exact_point IS NOT NULL` is included alongside `ST_Covers(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)::geography, gl.exact_point)`, PostgreSQL constant-folds the polygon parameter and utilises the partial GiST index `idx_grievance_locations_point_gist`.
