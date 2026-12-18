# LokSuno G8 — PostGIS Schema Inspection, Query-Plan Evidence & Officer Search Design Note

**Branch:** `feat/G8-radius-based-search`  
**Database Rule:** Read-only verification only. No migrations, schema edits, or synthetic live-DB writes were performed (`supabase/migrations/` intentionally untouched).

---

## 1. Existing Schema & Spatial Index Assessment

Inspection of [`20261127000500_app_grievances_and_privacy.sql`](../../supabase/migrations/20261127000500_app_grievances_and_privacy.sql) and [`20261127000800_indexes_grants_and_rls.sql`](../../supabase/migrations/20261127000800_indexes_grants_and_rls.sql) plus live `pg_indexes` confirmation on `app.grievance_locations`:
- `grievance_locations_pkey`: `CREATE UNIQUE INDEX grievance_locations_pkey ON app.grievance_locations USING btree (grievance_id)`
- `idx_grievance_locations_point_gist`: `CREATE INDEX idx_grievance_locations_point_gist ON app.grievance_locations USING gist (exact_point) WHERE (exact_point IS NOT NULL)`
- `idx_grievances_citizen_created`: `CREATE INDEX idx_grievances_citizen_created ON app.grievances USING btree (citizen_user_id, created_at DESC)`

**Conclusion:** Existing tables (`app.grievances`, `app.grievance_locations`), column type (`extensions.geography(Point, 4326)`), RLS policies (`grievance_locations_select`), and partial GiST spatial index (`idx_grievance_locations_point_gist`) fully support G8 radius queries without any new database tables, functions, or migrations.

---

## 2. Verified PostgreSQL Query-Plan Evidence

### A. Partial GiST Index Utilisation (`app.grievance_locations` with `exact_point IS NOT NULL`)
Executing `EXPLAIN (COSTS OFF)` inside a `BEGIN READ ONLY` transaction under `SET LOCAL ROLE authenticated` (with `SET LOCAL enable_seqscan = off` so the planner demonstrates index selectivity regardless of table row count):

```text
Index Scan using idx_grievance_locations_point_gist on grievance_locations gl
  Filter: ((ANY (grievance_id = (hashed SubPlan 6).col1))
           AND extensions.st_dwithin(exact_point, '0101000020E6100000068195438B5453406C09F9A067233340'::extensions.geography, '1000'::double precision, true))
```

Notice that PostgreSQL constant-folds `extensions.ST_SetSRID(extensions.ST_MakePoint(%s, %s), 4326)::extensions.geography` and activates the partial GiST index `idx_grievance_locations_point_gist` whenever `gl.exact_point IS NOT NULL` is included.

### B. Citizen-Scoped Joined Query Plan (`GET /api/v1/map/radius-search`)
On the full citizen-owned join (`app.grievances g JOIN app.grievance_locations gl` filtered by `g.citizen_user_id = %s` + `ST_DWithin` + `ST_Distance`), PostgreSQL combines citizen index pruning with location key lookup:

```text
Limit
  -> Sort
       Sort Key: (extensions.st_distance(gl.exact_point, '...::geography', true)), g.created_at DESC, g.id
       -> WindowAgg
            -> Nested Loop
                 -> Index Scan using idx_grievances_citizen_created on grievances g
                      Index Cond: (citizen_user_id = ...)
                      Filter: ((NOT is_sensitive) AND (NOT identity_hiding) AND ...)
                 -> Index Scan using category_master_pkey on category_master cm
                 -> Index Scan using grievance_locations_pkey on grievance_locations gl
                      Filter: ((exact_point IS NOT NULL) AND (confirmed_by_citizen_at IS NOT NULL)
                               AND (location_source = 'BROWSER_GPS_CONFIRMED')
                               AND extensions.st_dwithin(exact_point, '...::geography', '1000'::double precision, true))
```

---

## 3. Reusing Spatial Service for Future Department-Wide Officer Search (Design Boundary)

A future officer/supervisor radius search (out of scope for G8) can reuse `_validate_radius_search_params` and the PostGIS `ST_DWithin` + `ST_Distance` query structure while keeping citizen access rules strictly unchanged:
1. Introduce a separate officer-authenticated FastAPI route/dependency (never sharing `/api/v1/map/radius-search`).
2. Keep the PostgreSQL RLS session claim (`SET LOCAL ROLE authenticated` + `request.jwt.claim.sub`) so `app.grievances` and `app.grievance_locations` continue enforcing `app.staff_assignments` (`department_id`, `jurisdiction_id`, and `is_sensitive` / `assigned_officer_id` isolation) at the database layer.
3. For broad department queues (`10k+` rows per department), drive spatial selectivity via `idx_grievance_locations_point_gist` with `ST_DWithin` + `exact_point IS NOT NULL` rather than removing citizen ownership predicates from `search_citizen_grievances_within_radius`.
