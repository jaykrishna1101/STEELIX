# Migration Proposal: Supporting Manual Map Pin Placement Without Browser GPS

**Author:** Developer A (Feature G1 — `feat/G1-gps-map-picker`)  
**Target Owner:** Designated Supabase Database Migration Owner  
**Status:** Proposed only — **not applied** (`supabase/migrations/` intentionally untouched on `feat/G1-gps-map-picker`)

---

## 1. Problem Statement

Current [`20261127000500_app_grievances_and_privacy.sql`](../../supabase/migrations/20261127000500_app_grievances_and_privacy.sql#L125-L147) defines `app.grievance_locations` as:

```sql
location_source text NOT NULL DEFAULT 'UNKNOWN' CHECK (
    location_source IN ('BROWSER_GPS_CONFIRMED', 'LOCALITY_FALLBACK', 'UNKNOWN')
),
...
CONSTRAINT chk_gps_requires_consent_and_confirmation CHECK (
    location_source <> 'BROWSER_GPS_CONFIRMED'
    OR (
        exact_point IS NOT NULL
        AND consent_granted_at IS NOT NULL
        AND confirmed_by_citizen_at IS NOT NULL
    )
)
```

Because `location_source` only allows `'BROWSER_GPS_CONFIRMED'`, `'LOCALITY_FALLBACK'`, or `'UNKNOWN'`:
1. Citizens who grant browser GPS consent, inspect the detected location on the interactive map, optionally refine the pin, and confirm it can truthfully persist as `'BROWSER_GPS_CONFIRMED'`.
2. Citizens who decline GPS (or lack GPS) cannot currently persist a manually placed map pin without falsely claiming `'BROWSER_GPS_CONFIRMED'` or weakening `chk_gps_requires_consent_and_confirmation`, both of which are strictly prohibited.

Until this migration is reviewed and applied by the database migration owner, G1 restricts exact coordinates strictly to `'BROWSER_GPS_CONFIRMED'` and uses `'LOCALITY_FALLBACK'` (`exact_point = NULL`) whenever GPS is declined or unavailable.

---

## 2. Proposed Minimal Migration SQL

```sql
-- Proposed Migration (to be scheduled and applied by the migration owner):
-- Allow truthful persistence of manually placed citizen map pins without browser GPS.

ALTER TABLE app.grievance_locations
    DROP CONSTRAINT IF EXISTS grievance_locations_location_source_check;

ALTER TABLE app.grievance_locations
    ADD CONSTRAINT grievance_locations_location_source_check CHECK (
        location_source IN (
            'BROWSER_GPS_CONFIRMED',
            'MANUAL_MAP_PIN',
            'LOCALITY_FALLBACK',
            'UNKNOWN'
        )
    );

ALTER TABLE app.grievance_locations
    ADD CONSTRAINT chk_manual_pin_requires_point_and_confirmation CHECK (
        location_source <> 'MANUAL_MAP_PIN'
        OR (
            exact_point IS NOT NULL
            AND confirmed_by_citizen_at IS NOT NULL
            AND consent_granted_at IS NULL
        )
    );
```

---

## 3. Impact Assessment on Constraints, Grants & RLS

- **Preserved GPS Consent Constraint:** `chk_gps_requires_consent_and_confirmation` remains completely unchanged; `'BROWSER_GPS_CONFIRMED'` still strictly requires `exact_point`, `consent_granted_at`, and `confirmed_by_citizen_at`.
- **New Constraint (`chk_manual_pin_requires_point_and_confirmation`):** Guarantees manual pins still require `exact_point IS NOT NULL` and `confirmed_by_citizen_at IS NOT NULL`, while keeping `consent_granted_at IS NULL` so browser GPS consent is never fabricated.
- **RLS Policies (`20261127000800_indexes_grants_and_rls.sql`):**
  - `grievance_locations_select` (`USING (EXISTS (SELECT 1 FROM app.grievances g WHERE g.id = grievance_id AND (g.citizen_user_id = app.current_actor_id() OR g.assigned_officer_id = app.current_actor_id())))`): **No changes required** — exact points remain restricted to the submitting citizen and assigned officer regardless of `location_source`.
  - `grievance_locations_citizen_insert` (`WITH CHECK (EXISTS (SELECT 1 FROM app.grievances g WHERE g.id = grievance_id AND g.citizen_user_id = app.current_actor_id()))`): **No changes required**.
- **Privacy & Sensitive Grievances:** Because `grievance_locations_select` never opens broad/public read access and G1 never includes exact coordinates in `GrievanceListResponse` or PDF receipts, sensitive grievances remain protected.
