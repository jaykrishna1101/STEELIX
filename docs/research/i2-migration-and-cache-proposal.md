# Migration & Multi-Instance Cache Proposal: Honest Address-Geocoded Sources & Shared Geocoding Cache

**Author:** Developer A (Feature I2 — `feat/I2-geocoding-provider`)  
**Target Owner:** Designated Supabase Database Migration Owner  
**Status:** Proposed only — **not applied** (`supabase/migrations/` intentionally untouched on `feat/I2-geocoding-provider`)

---

## 1. Honest `location_source` Representation Gap

Under approved migration [`20261127000500_app_grievances_and_privacy.sql`](../../supabase/migrations/20261127000500_app_grievances_and_privacy.sql#L125-L147):
- `app.grievance_locations.location_source` `CHECK` constraint permits only:
  - `'BROWSER_GPS_CONFIRMED'` (with `chk_gps_requires_consent_and_confirmation` enforcing `consent_granted_at IS NOT NULL`)
  - `'LOCALITY_FALLBACK'`
  - `'UNKNOWN'`
- Therefore, in I2:
  - Address-searched / map-placed coordinates preview honestly on the map (`selectionOrigin = 'geocoded_search' | 'manual_map_pin'`) and populate `Locality / Area` **only on explicit citizen click**.
  - When submitting a grievance without consented browser GPS, `buildGrievanceLocationSubmission` returns `null` (`location_source = 'LOCALITY_FALLBACK'`) so LokSuno **never** falsely persists searched addresses or manually clicked markers as `'BROWSER_GPS_CONFIRMED'`.

### Proposed SQL Schema Update (Owner-Reviewed Only)

```sql
-- 1. Extend location_source constraint to represent geocoded/manual confirmed pins honestly
ALTER TABLE app.grievance_locations
    DROP CONSTRAINT IF EXISTS grievance_locations_location_source_check;

ALTER TABLE app.grievance_locations
    ADD CONSTRAINT grievance_locations_location_source_check CHECK (
        location_source IN (
            'BROWSER_GPS_CONFIRMED',
            'ADDRESS_GEOCODED_CONFIRMED',
            'MANUAL_MAP_PIN_CONFIRMED',
            'LOCALITY_FALLBACK',
            'UNKNOWN'
        )
    );

-- Keep strict consent & confirmation invariant: any non-fallback coordinate must be citizen-confirmed,
-- and BROWSER_GPS_CONFIRMED still strictly requires consent_granted_at IS NOT NULL.
ALTER TABLE app.grievance_locations
    DROP CONSTRAINT IF EXISTS chk_gps_requires_consent_and_confirmation;

ALTER TABLE app.grievance_locations
    ADD CONSTRAINT chk_location_source_integrity CHECK (
        (location_source <> 'BROWSER_GPS_CONFIRMED' OR (
            exact_point IS NOT NULL
            AND consent_granted_at IS NOT NULL
            AND confirmed_by_citizen_at IS NOT NULL
        ))
        AND (location_source NOT IN ('ADDRESS_GEOCODED_CONFIRMED', 'MANUAL_MAP_PIN_CONFIRMED') OR (
            exact_point IS NOT NULL
            AND confirmed_by_citizen_at IS NOT NULL
        ))
    );
```

---

## 2. Shared Cross-Instance Cache & Rate-Limiter Notes (Multi-Worker Deployments)

Currently, `GlobalRateLimiter` (`1 req/s`) and `BoundedTTLCache` (`512` entries, `24h` TTL) run cleanly in-memory for a single FastAPI worker process. If scaled horizontally across multiple FastAPI replicas against public Nominatim, an unshared process memory cache could exceed Nominatim's 1 req/s global policy across replicas.

For multi-instance production deployments:
1. Prefer upgrading to a self-hosted Nominatim instance or contracted commercial geocoder (`settings.geocoding_provider`) rather than relying on the free public Nominatim pool.
2. Add an optional backend-only shared PostgreSQL cache table (or Redis) keyed strictly by SHA-256 query hash (no citizen user IDs or private PII stored):

```sql
-- Proposed optional shared geocoding cache (backend-only service role / internal schema; no citizen PII)
CREATE TABLE IF NOT EXISTS app.geocoding_cache (
    cache_key text PRIMARY KEY,
    provider text NOT NULL,
    response_json jsonb NOT NULL,
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_geocoding_cache_expires
    ON app.geocoding_cache (expires_at);
```
