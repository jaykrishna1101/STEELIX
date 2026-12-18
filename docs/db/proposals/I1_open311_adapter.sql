-- Proposal I1: Open311 GeoReport v2 Inbound/Outbound Integration Adapter
-- Standardized municipal service discovery, cross-portal grievance interchange, and delivery audit.

CREATE TABLE IF NOT EXISTS app.open311_services (
    service_code text PRIMARY KEY,
    service_name text NOT NULL,
    description text NOT NULL,
    metadata boolean NOT NULL DEFAULT false,
    category_id text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.open311_delivery_audit (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    service_request_id text NOT NULL,
    direction text NOT NULL CHECK (direction IN ('INBOUND', 'OUTBOUND')),
    endpoint text NOT NULL,
    payload jsonb NOT NULL,
    status_code int NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_open311_audit_request
    ON app.open311_delivery_audit (service_request_id);

GRANT SELECT, INSERT ON app.open311_services TO authenticated;
GRANT SELECT, INSERT ON app.open311_delivery_audit TO authenticated;

ALTER TABLE app.open311_services ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.open311_delivery_audit ENABLE ROW LEVEL SECURITY;

CREATE POLICY open311_services_read ON app.open311_services
    FOR SELECT TO authenticated USING (true);

CREATE POLICY open311_audit_staff ON app.open311_delivery_audit
    FOR ALL TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM app.staff_assignments sa
            WHERE sa.user_id = auth.uid()
              AND sa.is_active = true
        )
    );
