"""Idempotent bootstrap script for provisioning the initial LokSuno platform administrator.

Reads credentials strictly from environment / local .env:
- LOKSUNO_BOOTSTRAP_ADMIN_EMAIL
- LOKSUNO_BOOTSTRAP_ADMIN_PASSWORD
- SUPABASE_URL
- SUPABASE_SECRET_KEY
- SUPABASE_MIGRATION_DATABASE_URL

Never prints passwords or secret keys.
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import httpx
import psycopg
from dotenv import load_dotenv

_REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(_REPO_ROOT / ".env", override=False)


def _require_env(name: str) -> str:
    value = (os.getenv(name) or "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _find_auth_user_by_email(
    client: httpx.Client,
    base_url: str,
    headers: dict[str, str],
    email: str,
) -> dict | None:
    page = 1
    while True:
        resp = client.get(
            f"{base_url}/auth/v1/admin/users",
            headers=headers,
            params={"page": page, "per_page": 200},
        )
        resp.raise_for_status()
        payload = resp.json()
        users = payload.get("users", []) if isinstance(payload, dict) else []
        for user in users:
            if str(user.get("email") or "").strip().lower() == email:
                return user
        if len(users) < 200:
            return None
        page += 1


def main() -> int:
    email = _require_env("LOKSUNO_BOOTSTRAP_ADMIN_EMAIL").lower()
    password = _require_env("LOKSUNO_BOOTSTRAP_ADMIN_PASSWORD")
    supabase_url = _require_env("SUPABASE_URL").rstrip("/")
    secret_key = _require_env("SUPABASE_SECRET_KEY")
    migration_db_url = _require_env("SUPABASE_MIGRATION_DATABASE_URL")

    headers = {
        "apikey": secret_key,
        "Authorization": f"Bearer {secret_key}",
        "Content-Type": "application/json",
    }

    created_new = False
    with httpx.Client(timeout=15.0) as client:
        existing = _find_auth_user_by_email(client, supabase_url, headers, email)
        if existing is None:
            resp = client.post(
                f"{supabase_url}/auth/v1/admin/users",
                headers=headers,
                json={
                    "email": email,
                    "password": password,
                    "email_confirm": True,
                    "user_metadata": {"display_name": "Platform Administrator"},
                },
            )
            resp.raise_for_status()
            user_data = resp.json()
            user_id = uuid.UUID(str(user_data["id"]))
            created_new = True
        else:
            user_id = uuid.UUID(str(existing["id"]))
            # Verify existing account without resetting its password.
            if not existing.get("email_confirmed_at"):
                resp = client.put(
                    f"{supabase_url}/auth/v1/admin/users/{user_id}",
                    headers=headers,
                    json={"email_confirm": True},
                )
                resp.raise_for_status()

    with psycopg.connect(migration_db_url) as conn:
        with conn.transaction():
            conn.execute(
                """
                INSERT INTO app.user_profiles (id, display_name)
                VALUES (%s, %s)
                ON CONFLICT (id) DO NOTHING;
                """,
                (user_id, "Platform Administrator"),
            )
            conn.execute(
                """
                INSERT INTO app.platform_admins (user_id, is_active, granted_by, notes)
                VALUES (%s, true, %s, 'Initial platform administrator bootstrap')
                ON CONFLICT (user_id) DO UPDATE
                SET is_active = true,
                    updated_at = now();
                """,
                (user_id, user_id),
            )

    action = "created and granted" if created_new else "verified and granted"
    print(f"Bootstrap complete: administrator {action} for user_id={user_id} ({email}).")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"Bootstrap failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
