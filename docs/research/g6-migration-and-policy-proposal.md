# Migration & Privacy Policy Proposal: Cross-Citizen Shared Grievance Heatmaps

**Author:** Developer A (Feature G6 — `feat/G6-geo-heatmaps-clustering`)  
**Target Owner:** Designated Supabase Database Migration Owner & Product Privacy Lead  
**Status:** Proposed only — **not applied** (`supabase/migrations/` intentionally untouched on `feat/G6-geo-heatmaps-clustering`)

---

## 1. Current Privacy Boundary

Under approved schema [`20261127000800_indexes_grants_and_rls.sql`](../../supabase/migrations/20261127000800_indexes_grants_and_rls.sql#L368-L379):
- Citizens can select only their own rows in `app.grievance_locations`.
- `is_sensitive = false` governs case classification for staff triage, **not** explicit citizen consent for public/cross-citizen spatial heatmaps.
- Therefore, in G6:
  - `GET /api/v1/map/heatmap` aggregates **only the authenticated citizen's own** non-sensitive confirmed GPS records (`grievance_heatmap`).
  - `shared_grievance_heatmap` remains **unavailable (`available = false`, `CROSS_CITIZEN_AGGREGATION_NOT_AUTHORISED`)**.

---

## 2. Proposed Schema & Policy Addition (For Future Approval)

Before enabling cross-citizen or public spatial density heatmaps, approve both:
1. **Explicit Public-Aggregate Policy Column / Consent**:
   - Require an explicit consent/policy flag (e.g. `allow_public_aggregate_heatmap boolean NOT NULL DEFAULT false` on `app.grievances` or explicit officer/supervisor RBAC scoping) rather than inferring public disclosure from `is_sensitive = false`.
2. **Minimum Privacy Threshold Approval (`k >= 5` minimum proposed starting baseline)**:
   - Note: `k = 5` is a **proposed baseline**, not a universal mathematical k-anonymity guarantee in sparse rural wards or against auxiliary time/category cross-filtering. Minimum grid resolution (`>= 0.005` deg ~ 550m), temporal coarsening, and cell suppression (`COUNT(*) >= 5`) must be reviewed by governance owners.
3. **Proposed Restricted SQL Function / Materialized Aggregate (Owner-Applied Only)**:

```sql
-- Proposed controlled aggregate view / SECURITY DEFINER RPC (to be reviewed by migration owner).
-- Grants execute strictly to authorized officer/supervisor paths or explicit public-policy callers.
CREATE OR REPLACE FUNCTION app.get_aggregated_grievance_heatmap(
    p_grid_deg double precision DEFAULT 0.01,
    p_min_count integer DEFAULT 5,
    p_category_id text DEFAULT NULL
)
RETURNS TABLE (
    cell_lat double precision,
    cell_lng double precision,
    grievance_count bigint
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT
        extensions.ST_Y(extensions.ST_SnapToGrid(gl.exact_point::extensions.geometry, GREATEST(p_grid_deg, 0.005))) AS cell_lat,
        extensions.ST_X(extensions.ST_SnapToGrid(gl.exact_point::extensions.geometry, GREATEST(p_grid_deg, 0.005))) AS cell_lng,
        COUNT(*) AS grievance_count
    FROM app.grievances g
    JOIN app.grievance_locations gl ON gl.grievance_id = g.id
    WHERE g.is_sensitive = false
      AND g.identity_hiding = false
      AND gl.location_source = 'BROWSER_GPS_CONFIRMED'
      AND gl.exact_point IS NOT NULL
      AND gl.confirmed_by_citizen_at IS NOT NULL
      AND (p_category_id IS NULL OR g.category_id = p_category_id)
    GROUP BY 1, 2
    HAVING COUNT(*) >= GREATEST(p_min_count, 5);
$$;
```

## 3. Security & Execution Plan
1. Confirm legal/product approval on minimum `p_min_count` (`>= 5`), minimum `p_grid_deg` (`>= 0.005`), and role/consent eligibility (`app.staff_assignments` vs public opt-in).
2. Add migration via designated migration owner using `SUPABASE_MIGRATION_DATABASE_URL`, with `REVOKE ALL ON FUNCTION ... FROM PUBLIC, anon`.
3. Never expose raw `exact_point` coordinates from unowned grievances to citizen clients; only return snapped grid centroids & counts above threshold.
