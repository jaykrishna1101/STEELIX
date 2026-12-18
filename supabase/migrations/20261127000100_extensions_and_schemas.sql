-- Migration 0001: Extensions, application schemas, and restricted runtime role
-- Single source of truth via Supabase CLI migrations (do not use Alembic).

CREATE SCHEMA IF NOT EXISTS extensions;
CREATE SCHEMA IF NOT EXISTS source_raw;
CREATE SCHEMA IF NOT EXISTS app;

CREATE EXTENSION IF NOT EXISTS postgis WITH SCHEMA extensions;
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;

-- Restricted application runtime role for FastAPI DATABASE_URL.
-- Must NEVER have SUPERUSER or BYPASSRLS privileges.
-- Password/LOGIN activation is performed out-of-band on the hosted project (never commit secrets).
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hackfusion_app') THEN
        CREATE ROLE hackfusion_app NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOINHERIT;
    END IF;
END
$$;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        EXECUTE 'GRANT anon TO hackfusion_app';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        EXECUTE 'GRANT authenticated TO hackfusion_app';
    END IF;
END
$$;
