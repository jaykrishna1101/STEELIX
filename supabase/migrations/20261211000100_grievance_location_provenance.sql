-- Migration: Expand app.grievance_locations.location_source provenance enum (BL-06)
-- Preserves consent requirement strictly for BROWSER_GPS_CONFIRMED while allowing
-- citizen-confirmed geocoded search and manually placed map pins without spoofing GPS.

ALTER TABLE app.grievance_locations
    DROP CONSTRAINT IF EXISTS grievance_locations_location_source_check;

ALTER TABLE app.grievance_locations
    ADD CONSTRAINT grievance_locations_location_source_check CHECK (
        location_source IN (
            'BROWSER_GPS_CONFIRMED',
            'GEOCODED_SEARCH_CONFIRMED',
            'MANUAL_MAP_PIN_CONFIRMED',
            'LOCALITY_FALLBACK',
            'UNKNOWN'
        )
    );

ALTER TABLE app.grievance_locations
    DROP CONSTRAINT IF EXISTS chk_confirmed_non_gps_coords;

ALTER TABLE app.grievance_locations
    ADD CONSTRAINT chk_confirmed_non_gps_coords CHECK (
        location_source NOT IN ('GEOCODED_SEARCH_CONFIRMED', 'MANUAL_MAP_PIN_CONFIRMED')
        OR (
            exact_point IS NOT NULL
            AND confirmed_by_citizen_at IS NOT NULL
        )
    );
