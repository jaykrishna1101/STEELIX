# POC-01 — Supabase Data and Security Validation

- **Status:** **BLOCKED** (awaiting live PostgreSQL / Supabase instance)
- **Date:** 2026-11-25
- **Scope:** Validate `PostGIS`, `pgvector`, default-deny PostgreSQL RLS (anonymous denial, citizen ownership, officer department/jurisdiction scope, supervisor scope, `NULL`-scope fail-closed behavior, sensitive-record isolation), index plans, and absence of service-role credentials in frontend assets.

## 1. Environment Inspection Findings

Checked on `2026-11-25`:
- `supabase` CLI: **not installed**
- `psql` CLI: **not installed**
- `docker` CLI: installed (`C:\Program Files\Docker\Docker\resources\bin\docker.exe`), **Docker Desktop daemon not running** (`//./pipe/dockerDesktopLinuxEngine` unavailable)
- Local PostgreSQL Windows service: **none**
- `.env`: **not present** (`POC01_DATABASE_URL`, `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY` unset)

Because no live isolated Supabase/PostgreSQL database is available yet, extension versions (`PostGIS`, `pgvector`), live RLS execution, and `EXPLAIN` query plans remain unverified against a running engine.

## 2. Prepared POC-01 Artifacts

- [infrastructure/database/poc01/01_setup_extensions_and_model.sql](../../../infrastructure/database/poc01/01_setup_extensions_and_model.sql) — disposable `poc01_*` tables, `extensions` schema (`postgis`, `vector`), non-superuser test roles (`poc01_anon`, `poc01_authenticated`), GIST/HNSW/btree indexes.
- [infrastructure/database/poc01/02_enable_rls_and_policies.sql](../../../infrastructure/database/poc01/02_enable_rls_and_policies.sql) — explicit `REVOKE ALL`, least-privilege `GRANT SELECT`, `ENABLE`/`FORCE ROW LEVEL SECURITY`, default-deny policies for citizen, officer, supervisor, `NULL`-department denial, and sensitive-detail isolation.
- [infrastructure/database/poc01/99_cleanup.sql](../../../infrastructure/database/poc01/99_cleanup.sql) — manual cleanup script for `poc01_*` objects only.
- [backend/tests/test_poc01_security.py](../../../backend/tests/test_poc01_security.py) — offline frontend secret-exposure tests + live `psycopg` RLS/extension integration tests.

## 3. Manual Steps Required to Unblock & Execute

Choose one isolated target database:

1. **Option A — Local Supabase stack (Docker):**
   - Start Docker Desktop.
   - Run `npx supabase init` and `npx supabase start` (or install Supabase CLI) in an isolated local setup.
   - Set `POC01_DATABASE_URL` in `.env` to the local Supabase Postgres connection string (port `54322`).
2. **Option B — Isolated Development Supabase Project:**
   - Create a dedicated development Supabase project (never production).
   - Copy its Postgres connection URI into `POC01_DATABASE_URL` in `.env` (plus `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`).

Then run:

```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests\test_poc01_security.py -v
```

Record the printed `PostGIS_Full_Version()`, `vector` `extversion`, `EXPLAIN` output, and full `pytest` pass count in this file before proceeding to **POC-02**, then run `99_cleanup.sql` manually when done.
