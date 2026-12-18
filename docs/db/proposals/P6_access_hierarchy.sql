-- Proposal P6: Configurable Role-Based Access Hierarchy & Staff Provisioning
-- Enforces RBAC permissions across Citizen, Officer, Supervisor, and Admin tiers.

CREATE TABLE IF NOT EXISTS app.role_permissions (
    role text NOT NULL CHECK (role IN ('citizen', 'officer', 'supervisor', 'admin')),
    permission_code text NOT NULL,
    description text NOT NULL,
    PRIMARY KEY (role, permission_code)
);

CREATE TABLE IF NOT EXISTS app.staff_provisioning_audit (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    admin_user_id uuid NOT NULL REFERENCES app.user_profiles(id),
    target_user_id uuid NOT NULL REFERENCES app.user_profiles(id),
    assigned_role text NOT NULL CHECK (assigned_role IN ('officer', 'supervisor', 'admin')),
    department_id uuid NULL REFERENCES app.departments(id),
    action text NOT NULL CHECK (action IN ('ASSIGN', 'REVOKE', 'PROMOTE', 'DEMOTE')),
    reason text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_staff_provisioning_target
    ON app.staff_provisioning_audit (target_user_id);

GRANT SELECT ON app.role_permissions TO authenticated;
GRANT SELECT, INSERT ON app.staff_provisioning_audit TO authenticated;

ALTER TABLE app.role_permissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.staff_provisioning_audit ENABLE ROW LEVEL SECURITY;

CREATE POLICY role_permissions_read ON app.role_permissions
    FOR SELECT TO authenticated USING (true);

CREATE POLICY staff_provisioning_admin ON app.staff_provisioning_audit
    FOR ALL TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = auth.uid()
              AND sa.is_active = true
              AND sa.role = 'admin'
        )
    );
