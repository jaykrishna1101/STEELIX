"""Transaction-local PostgreSQL RLS context helpers for FastAPI runtime access."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg

from app.core.config import Settings, get_settings


@contextmanager
def open_rls_transaction(
    user_id: uuid.UUID,
    settings: Settings | None = None,
    role: str = "authenticated",
) -> Iterator[psycopg.Connection]:
    """Open a restricted runtime DB transaction with transaction-local identity context.

    Uses DATABASE_URL (which must connect as a non-superuser, NOBYPASSRLS role such as
    hackfusion_app), switches via `SET LOCAL ROLE`, and applies `set_config(..., true)` so
    pooled connections never retain a previous request's identity context.
    """
    if role not in {"anon", "authenticated"}:
        raise ValueError(f"Unsupported PostgreSQL RLS runtime role: {role}")

    cfg = settings or get_settings()
    if not cfg.database_url:
        raise RuntimeError("DATABASE_URL is not configured for runtime database access.")

    with psycopg.connect(cfg.database_url) as conn:
        with conn.transaction():
            conn.execute(f"SET LOCAL ROLE {role}")
            conn.execute("SELECT set_config('request.jwt.claim.sub', %s, true)", (str(user_id),))
            conn.execute(
                "SELECT set_config('request.jwt.claim.role', %s, true)",
                (role,),
            )
            yield conn


@contextmanager
def open_backend_service_transaction(
    settings: Settings | None = None,
    *,
    actor_user_id: uuid.UUID | None = None,
) -> Iterator[psycopg.Connection]:
    """Open a server-only transaction for trusted backend tasks (webhooks & workers).

    Activates transaction-local `app.execution_context = 'backend_worker'` and switches to
    `loksuno_service_worker` (NOSUPERUSER, NOBYPASSRLS) when provisioned so restricted
    NOINHERIT application roles never run with ambient or bypassed privileges.
    """
    cfg = settings or get_settings()
    if not cfg.database_url:
        raise RuntimeError("DATABASE_URL is not configured for runtime database access.")

    with psycopg.connect(cfg.database_url) as conn:
        with conn.transaction():
            conn.execute(
                """
                DO $$
                BEGIN
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'loksuno_service_worker') THEN
                        EXECUTE 'SET LOCAL ROLE loksuno_service_worker';
                    END IF;
                END
                $$;
                """
            )
            conn.execute("SELECT set_config('app.execution_context', 'backend_worker', true)")
            if actor_user_id is not None:
                conn.execute(
                    "SELECT set_config('request.jwt.claim.sub', %s, true)",
                    (str(actor_user_id),),
                )
            yield conn
