-- =============================================================================
-- Migration: 20261207000200_citizen_profile_and_grievance_details.sql
-- Purpose  : Additive citizen profile contact/home-location columns and
--            structured optional grievance incident details.
--
-- Separation of concerns:
--   1. Account/profile info (app.user_profiles): optional contact_phone,
--      home_jurisdiction_id, home_locality, home_postal_code.
--      Never touches auth.users, login identifiers, or role_assignments.
--   2. Grievance incident info (app.grievances): optional incident_date,
--      incident_duration, reference_number, desired_outcome.
--
-- Backward-compatibility & rollback notes:
--   - All columns are nullable with no default side effects on existing rows.
--   - Rewriting profile rows never modifies submitted grievance rows.
--   - Rollback (if ever needed before application traffic writes data):
--       ALTER TABLE app.grievances
--         DROP COLUMN IF EXISTS desired_outcome,
--         DROP COLUMN IF EXISTS reference_number,
--         DROP COLUMN IF EXISTS incident_duration,
--         DROP COLUMN IF EXISTS incident_date;
--       ALTER TABLE app.user_profiles
--         DROP COLUMN IF EXISTS home_postal_code,
--         DROP COLUMN IF EXISTS home_locality,
--         DROP COLUMN IF EXISTS home_jurisdiction_id,
--         DROP COLUMN IF EXISTS contact_phone;
-- =============================================================================

-- 1. Citizen profile optional contact & default home location columns
ALTER TABLE app.user_profiles
    ADD COLUMN IF NOT EXISTS contact_phone text NULL,
    ADD COLUMN IF NOT EXISTS home_jurisdiction_id uuid NULL
        REFERENCES app.jurisdictions(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS home_locality text NULL,
    ADD COLUMN IF NOT EXISTS home_postal_code text NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_user_profiles_contact_phone'
          AND conrelid = 'app.user_profiles'::regclass
    ) THEN
        ALTER TABLE app.user_profiles
            ADD CONSTRAINT chk_user_profiles_contact_phone
            CHECK (contact_phone IS NULL OR contact_phone ~ '^\+?[0-9]{10,15}$');
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_user_profiles_home_locality_len'
          AND conrelid = 'app.user_profiles'::regclass
    ) THEN
        ALTER TABLE app.user_profiles
            ADD CONSTRAINT chk_user_profiles_home_locality_len
            CHECK (
                home_locality IS NULL
                OR char_length(btrim(home_locality)) BETWEEN 1 AND 200
            );
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_user_profiles_home_postal_code'
          AND conrelid = 'app.user_profiles'::regclass
    ) THEN
        ALTER TABLE app.user_profiles
            ADD CONSTRAINT chk_user_profiles_home_postal_code
            CHECK (home_postal_code IS NULL OR home_postal_code ~ '^[1-9][0-9]{5}$');
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_user_profiles_home_jurisdiction_id
    ON app.user_profiles (home_jurisdiction_id)
    WHERE home_jurisdiction_id IS NOT NULL;

-- Preserve existing column-level grant discipline on app.user_profiles
GRANT INSERT (
    contact_phone,
    home_jurisdiction_id,
    home_locality,
    home_postal_code
) ON TABLE app.user_profiles TO authenticated;

GRANT UPDATE (
    contact_phone,
    home_jurisdiction_id,
    home_locality,
    home_postal_code
) ON TABLE app.user_profiles TO authenticated;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'loksuno_service_worker') THEN
        GRANT SELECT ON TABLE app.user_profiles TO loksuno_service_worker;
        GRANT INSERT (
            id,
            display_name,
            preferred_language,
            contact_phone,
            home_jurisdiction_id,
            home_locality,
            home_postal_code
        ) ON TABLE app.user_profiles TO loksuno_service_worker;
        GRANT UPDATE (
            display_name,
            preferred_language,
            contact_phone,
            home_jurisdiction_id,
            home_locality,
            home_postal_code,
            updated_at
        ) ON TABLE app.user_profiles TO loksuno_service_worker;
    END IF;
END $$;

-- 2. Grievance optional structured incident details
ALTER TABLE app.grievances
    ADD COLUMN IF NOT EXISTS incident_date date NULL,
    ADD COLUMN IF NOT EXISTS incident_duration text NULL,
    ADD COLUMN IF NOT EXISTS reference_number text NULL,
    ADD COLUMN IF NOT EXISTS desired_outcome text NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_grievances_incident_date'
          AND conrelid = 'app.grievances'::regclass
    ) THEN
        ALTER TABLE app.grievances
            ADD CONSTRAINT chk_grievances_incident_date
            CHECK (incident_date IS NULL OR incident_date >= DATE '1950-01-01');
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_grievances_incident_duration'
          AND conrelid = 'app.grievances'::regclass
    ) THEN
        ALTER TABLE app.grievances
            ADD CONSTRAINT chk_grievances_incident_duration
            CHECK (
                incident_duration IS NULL
                OR incident_duration IN (
                    'today_new',
                    'days_1_7',
                    'weeks_1_4',
                    'months_1_6',
                    'months_6_plus',
                    'ongoing',
                    'unknown'
                )
            );
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_grievances_reference_number_len'
          AND conrelid = 'app.grievances'::regclass
    ) THEN
        ALTER TABLE app.grievances
            ADD CONSTRAINT chk_grievances_reference_number_len
            CHECK (
                reference_number IS NULL
                OR char_length(btrim(reference_number)) BETWEEN 1 AND 100
            );
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_grievances_desired_outcome_len'
          AND conrelid = 'app.grievances'::regclass
    ) THEN
        ALTER TABLE app.grievances
            ADD CONSTRAINT chk_grievances_desired_outcome_len
            CHECK (
                desired_outcome IS NULL
                OR char_length(btrim(desired_outcome)) BETWEEN 1 AND 500
            );
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_grievances_reference_number
    ON app.grievances (reference_number)
    WHERE reference_number IS NOT NULL;
