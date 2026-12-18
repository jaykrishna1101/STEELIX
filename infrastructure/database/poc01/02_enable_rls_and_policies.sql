-- POC-01: Default-deny RLS policies & explicit privilege grants
-- Note: Creating an RLS policy does NOT remove existing table grants.
-- We explicitly revoke PUBLIC/anon privileges before granting least-privilege SELECT.

CREATE OR REPLACE FUNCTION public.poc01_current_user_id()
RETURNS uuid
LANGUAGE sql
STABLE
AS $$
    SELECT NULLIF(current_setting('request.jwt.claim.sub', true), '')::uuid;
$$;

REVOKE ALL ON
    public.poc01_departments,
    public.poc01_jurisdictions,
    public.poc01_staff_assignments,
    public.poc01_grievances,
    public.poc01_grievance_sensitive_details
FROM PUBLIC, poc01_anon, poc01_authenticated;

GRANT USAGE ON SCHEMA public, extensions TO poc01_authenticated;

-- Authenticated users can read department/jurisdiction reference metadata
GRANT SELECT ON public.poc01_departments, public.poc01_jurisdictions TO poc01_authenticated;
-- Authenticated users can only read their own staff assignment row (no INSERT/UPDATE/DELETE)
GRANT SELECT ON public.poc01_staff_assignments TO poc01_authenticated;
-- Grievances & sensitive details are SELECT-granted to authenticated role ONLY; RLS enforces row isolation
GRANT SELECT ON public.poc01_grievances, public.poc01_grievance_sensitive_details TO poc01_authenticated;

ALTER TABLE public.poc01_departments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.poc01_jurisdictions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.poc01_staff_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.poc01_grievances ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.poc01_grievance_sensitive_details ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.poc01_departments FORCE ROW LEVEL SECURITY;
ALTER TABLE public.poc01_jurisdictions FORCE ROW LEVEL SECURITY;
ALTER TABLE public.poc01_staff_assignments FORCE ROW LEVEL SECURITY;
ALTER TABLE public.poc01_grievances FORCE ROW LEVEL SECURITY;
ALTER TABLE public.poc01_grievance_sensitive_details FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS poc01_departments_read ON public.poc01_departments;
CREATE POLICY poc01_departments_read ON public.poc01_departments
    FOR SELECT TO poc01_authenticated
    USING (public.poc01_current_user_id() IS NOT NULL);

DROP POLICY IF EXISTS poc01_jurisdictions_read ON public.poc01_jurisdictions;
CREATE POLICY poc01_jurisdictions_read ON public.poc01_jurisdictions
    FOR SELECT TO poc01_authenticated
    USING (public.poc01_current_user_id() IS NOT NULL);

DROP POLICY IF EXISTS poc01_staff_self_read ON public.poc01_staff_assignments;
CREATE POLICY poc01_staff_self_read ON public.poc01_staff_assignments
    FOR SELECT TO poc01_authenticated
    USING (user_id = public.poc01_current_user_id());

-- 1. Citizen ownership isolation
DROP POLICY IF EXISTS poc01_grievances_citizen_select ON public.poc01_grievances;
CREATE POLICY poc01_grievances_citizen_select ON public.poc01_grievances
    FOR SELECT TO poc01_authenticated
    USING (citizen_user_id = public.poc01_current_user_id());

-- 2. Officer scope: non-NULL matching department, plus explicit assignment OR matching non-sensitive jurisdiction
DROP POLICY IF EXISTS poc01_grievances_officer_select ON public.poc01_grievances;
CREATE POLICY poc01_grievances_officer_select ON public.poc01_grievances
    FOR SELECT TO poc01_authenticated
    USING (
        poc01_grievances.department_id IS NOT NULL
        AND EXISTS (
            SELECT 1
            FROM public.poc01_staff_assignments sa
            WHERE sa.user_id = public.poc01_current_user_id()
              AND sa.role = 'officer'
              AND sa.department_id IS NOT NULL
              AND sa.department_id = poc01_grievances.department_id
              AND (
                  poc01_grievances.assigned_officer_id = sa.user_id
                  OR (
                      poc01_grievances.is_sensitive = false
                      AND sa.jurisdiction_id IS NOT NULL
                      AND poc01_grievances.jurisdiction_id = sa.jurisdiction_id
                  )
              )
        )
    );

-- 3. Supervisor scope: non-NULL matching department + optional jurisdiction scope, non-sensitive only
DROP POLICY IF EXISTS poc01_grievances_supervisor_select ON public.poc01_grievances;
CREATE POLICY poc01_grievances_supervisor_select ON public.poc01_grievances
    FOR SELECT TO poc01_authenticated
    USING (
        poc01_grievances.department_id IS NOT NULL
        AND poc01_grievances.is_sensitive = false
        AND EXISTS (
            SELECT 1
            FROM public.poc01_staff_assignments sa
            WHERE sa.user_id = public.poc01_current_user_id()
              AND sa.role = 'supervisor'
              AND sa.department_id IS NOT NULL
              AND sa.department_id = poc01_grievances.department_id
              AND (
                  sa.jurisdiction_id IS NULL
                  OR poc01_grievances.jurisdiction_id = sa.jurisdiction_id
              )
        )
    );

-- 4. Sensitive details table: only citizen owner or explicitly assigned officer
DROP POLICY IF EXISTS poc01_sensitive_details_select ON public.poc01_grievance_sensitive_details;
CREATE POLICY poc01_sensitive_details_select ON public.poc01_grievance_sensitive_details
    FOR SELECT TO poc01_authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM public.poc01_grievances g
            WHERE g.id = poc01_grievance_sensitive_details.grievance_id
              AND (
                  g.citizen_user_id = public.poc01_current_user_id()
                  OR g.assigned_officer_id = public.poc01_current_user_id()
              )
        )
    );
