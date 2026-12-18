-- POC-01: Safe cleanup script for disposable POC tables, functions, and roles.
-- Do NOT run automatically; run manually when POC-01 validation is finished.

DROP TABLE IF EXISTS public.poc01_grievance_sensitive_details CASCADE;
DROP TABLE IF EXISTS public.poc01_grievances CASCADE;
DROP TABLE IF EXISTS public.poc01_staff_assignments CASCADE;
DROP TABLE IF EXISTS public.poc01_jurisdictions CASCADE;
DROP TABLE IF EXISTS public.poc01_departments CASCADE;

DROP FUNCTION IF EXISTS public.poc01_current_user_id();

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'poc01_anon') THEN
        DROP ROLE poc01_anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'poc01_authenticated') THEN
        DROP ROLE poc01_authenticated;
    END IF;
END
$$;
