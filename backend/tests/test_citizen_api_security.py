"""End-to-end API, JWT verification, and hosted RLS security tests for LokSuno Phase 1."""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen, verify_supabase_access_token
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.main import create_app

MIGRATION_DB_URL = os.environ.get("SUPABASE_MIGRATION_DATABASE_URL")
RUNTIME_DB_URL = os.environ.get("DATABASE_URL")
REQUIRES_HOSTED_DB = pytest.mark.skipif(
    not (MIGRATION_DB_URL and RUNTIME_DB_URL),
    reason="Hosted Supabase SUPABASE_MIGRATION_DATABASE_URL and DATABASE_URL are required.",
)


def test_unauthenticated_requests_rejected_401() -> None:
    """Every protected LokSuno endpoint must reject unauthenticated callers with 401."""
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_project_ref="example",
        )
    )
    client = TestClient(app)

    for method, path in [
        ("GET", "/api/v1/me/profile"),
        ("PUT", "/api/v1/me/profile"),
        ("GET", "/api/v1/catalog/categories"),
        ("GET", "/api/v1/catalog/jurisdictions"),
        ("POST", "/api/v1/grievances"),
        ("GET", "/api/v1/grievances"),
        ("GET", "/api/v1/grievances/LS-2026-ABCDEF12"),
        ("GET", "/api/v1/grievances/LS-2026-ABCDEF12/receipt.pdf"),
        ("GET", "/api/v1/map/layers"),
        ("GET", "/api/v1/map/heatmap"),
        ("GET", "/api/v1/map/radius-search?latitude=19.1383&longitude=77.3210&radius_metres=1000"),
        ("POST", "/api/v1/map/area-search"),
        ("GET", "/api/v1/geocoding/search?q=Vazirabad+Nanded"),
        ("GET", "/api/v1/geocoding/reverse?latitude=19.1383&longitude=77.3210"),
    ]:
        res = client.request(method, path)
        assert res.status_code == 401, f"{method} {path} returned {res.status_code}"


def test_es256_jwks_jwt_verification_and_rejections() -> None:
    """Verify ES256 signature, issuer, audience, and expiry checks with real EC keys."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(private_key.public_key()))
    public_jwk["kid"] = "test-kid-1"
    public_jwk["use"] = "sig"
    public_jwk["alg"] = "ES256"

    settings = Settings(
        app_env="test",
        supabase_url="https://derkqrxjvjwyhkpbugsf.supabase.co",
        supabase_project_ref="derkqrxjvjwyhkpbugsf",
    )
    sub_uuid = uuid.uuid4()
    now = datetime.now(UTC)

    class _FakeSigningKey:
        def __init__(self, key_obj: object) -> None:
            self.key = key_obj

    class _FakeJWKClient:
        def get_signing_key_from_jwt(self, _token: str) -> _FakeSigningKey:
            return _FakeSigningKey(private_key.public_key())

    def make_token(**overrides: object) -> str:
        payload: dict[str, object] = {
            "sub": str(sub_uuid),
            "email": "Citizen.Test@Example.com",
            "aud": "authenticated",
            "iss": "https://derkqrxjvjwyhkpbugsf.supabase.co/auth/v1",
            "exp": int((now + timedelta(minutes=10)).timestamp()),
            "iat": int(now.timestamp()),
        }
        payload.update(overrides)
        return jwt.encode(payload, private_key, algorithm="ES256", headers={"kid": "test-kid-1"})

    with patch("app.core.auth._get_jwk_client", return_value=_FakeJWKClient()):
        verified = verify_supabase_access_token(make_token(), settings)
        assert verified.user_id == sub_uuid
        assert verified.email == "citizen.test@example.com"

        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exp_err:
            verify_supabase_access_token(
                make_token(exp=int((now - timedelta(minutes=2)).timestamp())),
                settings,
            )
        assert exp_err.value.status_code == 401

        with pytest.raises(HTTPException) as iss_err:
            verify_supabase_access_token(
                make_token(iss="https://other-project.supabase.co/auth/v1"),
                settings,
            )
        assert iss_err.value.status_code == 401

        with pytest.raises(HTTPException) as aud_err:
            verify_supabase_access_token(make_token(aud="anon"), settings)
        assert aud_err.value.status_code == 401

        other_key = ec.generate_private_key(ec.SECP256R1())
        bad_sig = jwt.encode(
            {
                "sub": str(sub_uuid),
                "aud": "authenticated",
                "iss": "https://derkqrxjvjwyhkpbugsf.supabase.co/auth/v1",
                "exp": int((now + timedelta(minutes=10)).timestamp()),
            },
            other_key,
            algorithm="ES256",
            headers={"kid": "test-kid-1"},
        )
        with pytest.raises(HTTPException) as sig_err:
            verify_supabase_access_token(bad_sig, settings)
        assert sig_err.value.status_code == 401


@REQUIRES_HOSTED_DB
def test_citizen_api_isolation_validation_and_rls_enforcement() -> None:
    """Exercise full Phase 1 API + PostgreSQL RLS isolation on hosted Hackfusion_4."""
    assert MIGRATION_DB_URL is not None and RUNTIME_DB_URL is not None
    settings = Settings(app_env="test", database_url=RUNTIME_DB_URL)

    citizen_a = uuid.uuid4()
    citizen_b = uuid.uuid4()
    email_a = f"loksuno-a-{citizen_a.hex[:8]}@example.invalid"
    email_b = f"loksuno-b-{citizen_b.hex[:8]}@example.invalid"

    with psycopg.connect(MIGRATION_DB_URL) as admin_conn:
        with admin_conn.transaction():
            for uid, em in ((citizen_a, email_a), (citizen_b, email_b)):
                admin_conn.execute(
                    """
                    INSERT INTO auth.users (
                        id, instance_id, aud, role, email, created_at, updated_at
                    )
                    VALUES (
                        %s, '00000000-0000-0000-0000-000000000000',
                        'authenticated', 'authenticated', %s, now(), now()
                    );
                    """,
                    (uid, em),
                )

    current_actor: dict[str, AuthenticatedCitizen] = {
        "user": AuthenticatedCitizen(user_id=citizen_a, email=email_a)
    }
    app = create_app(settings)
    app.dependency_overrides[get_current_citizen] = lambda: current_actor["user"]
    client = TestClient(app)

    try:
        # 1. Initial profile incomplete for Citizen A (on_auth_user_created created blank profile)
        prof_initial = client.get("/api/v1/me/profile")
        assert prof_initial.status_code == 200
        assert prof_initial.json()["profile_complete"] is False
        assert prof_initial.json()["email"] == email_a

        # 2. Rejects attempts to inject role/email/user_id on profile update
        bad_prof = client.put(
            "/api/v1/me/profile",
            json={
                "display_name": "Asha Patil",
                "preferred_language": "mr",
                "role": "officer",
            },
        )
        assert bad_prof.status_code == 422

        # 3. Valid profile completion
        prof_done = client.put(
            "/api/v1/me/profile",
            json={"display_name": "Asha Patil", "preferred_language": "mr"},
        )
        assert prof_done.status_code == 200
        assert prof_done.json()["profile_complete"] is True
        assert prof_done.json()["account_role"] == "citizen"

        # 4. Catalog endpoints return real imported categories (30) & talukas (16)
        cats_res = client.get("/api/v1/catalog/categories")
        juris_res = client.get("/api/v1/catalog/jurisdictions")
        assert cats_res.status_code == 200 and len(cats_res.json()) == 30
        assert juris_res.status_code == 200 and len(juris_res.json()) == 16

        water_cat = next(c for c in cats_res.json() if c["category_id"] == "C003")
        sensitive_cat = next(c for c in cats_res.json() if c["category_id"] == "C017")
        nanded = next(j for j in juris_res.json() if j["jurisdiction_code"] == "TALUKA-NANDED")

        # 5. Rejects invalid category/subcategory mismatch
        bad_combo = client.post(
            "/api/v1/grievances",
            json={
                "title": "Broken pipeline near market",
                "category_id": "C001",
                "subcategory": "Pipeline leakage",
                "description": "Main water supply pipe leaking since morning near bus stand.",
                "jurisdiction_id": nanded["id"],
                "locality": "Shivaji Nagar",
            },
        )
        assert bad_combo.status_code == 422

        # 6. Rejects client-supplied policy/user_id/status overrides
        forged_payload = client.post(
            "/api/v1/grievances",
            json={
                "title": "Broken pipeline near market",
                "category_id": "C003",
                "subcategory": water_cat["subcategory"],
                "description": "Main water supply pipe leaking since morning near bus stand.",
                "jurisdiction_id": nanded["id"],
                "locality": "Shivaji Nagar",
                "citizen_user_id": str(citizen_b),
                "priority": "CRITICAL",
                "status": "RESOLVED",
            },
        )
        assert forged_payload.status_code == 422

        # 7. Valid manual grievance submission persists atomically with initial SUBMITTED history
        create_res = client.post(
            "/api/v1/grievances",
            json={
                "title": "Water pipeline burst near Shivaji Nagar",
                "category_id": "C003",
                "subcategory": water_cat["subcategory"],
                "description": "Drinking water pipeline burst outside Ward 4 school since morning.",
                "jurisdiction_id": nanded["id"],
                "locality": "Shivaji Nagar",
            },
        )
        assert create_res.status_code == 201
        created = create_res.json()
        assert created["tracking_ref"].startswith("LS-")
        assert created["canonical_status"] == "SUBMITTED"
        assert created["status_label"] == "Submitted"
        assert created["department_name"] == water_cat["responsible_department_name"]
        assert created["priority"] == water_cat["default_priority"]
        assert len(created["status_history"]) == 1
        assert created["status_history"][0]["to_status"] == "SUBMITTED"
        assert created["status_history"][0]["actor_kind"] == "citizen"

        # 8. Sensitive category grievance retains strict sensitive flags & privacy summary
        sens_res = client.post(
            "/api/v1/grievances",
            json={
                "title": "Need support for safety incident",
                "category_id": "C017",
                "subcategory": sensitive_cat["subcategory"],
                "description": (
                    "Private report requesting confidential handling from Women Support Cell."
                ),
                "jurisdiction_id": nanded["id"],
                "locality": "Taroda",
            },
        )
        assert sens_res.status_code == 201
        sens_created = sens_res.json()
        assert sens_created["is_sensitive"] is True
        assert sens_created["identity_hiding"] is True

        # 9. Re-fetch list & detail (simulating browser refresh)
        list_a = client.get("/api/v1/grievances")
        assert list_a.status_code == 200
        assert list_a.json()["counts"]["total"] == 2
        assert list_a.json()["counts"]["under_review"] == 2

        detail_a = client.get(f"/api/v1/grievances/{created['tracking_ref']}")
        assert detail_a.status_code == 200
        assert detail_a.json()["id"] == created["id"]

        # 10. Citizen B cannot see Citizen A's profile or grievances
        current_actor["user"] = AuthenticatedCitizen(user_id=citizen_b, email=email_b)
        prof_b = client.get("/api/v1/me/profile")
        assert prof_b.status_code == 200
        assert prof_b.json()["display_name"] is None

        list_b = client.get("/api/v1/grievances")
        assert list_b.status_code == 200
        assert list_b.json()["counts"]["total"] == 0
        assert list_b.json()["items"] == []

        cross_detail = client.get(f"/api/v1/grievances/{created['tracking_ref']}")
        assert cross_detail.status_code == 404

        # 11. Direct PostgreSQL RLS hardening assertions under hackfusion_app runtime role
        with open_rls_transaction(citizen_a, settings=settings) as rls_conn:
            # Citizen cannot mutate status via RLS (0 rows updated; remains SUBMITTED)
            upd_res = rls_conn.execute(
                "UPDATE app.grievances SET status = 'RESOLVED' WHERE id = %s;",
                (uuid.UUID(created["id"]),),
            )
            assert upd_res.rowcount == 0
            status_check = rls_conn.execute(
                "SELECT status FROM app.grievances WHERE id = %s;",
                (uuid.UUID(created["id"]),),
            ).fetchone()
            assert status_check is not None and status_check[0] == "SUBMITTED"

            # Citizen lacks column-level UPDATE privilege on priority/department/sla
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                rls_conn.execute(
                    "UPDATE app.grievances SET priority = 'CRITICAL' WHERE id = %s;",
                    (uuid.UUID(created["id"]),),
                )

        with open_rls_transaction(citizen_a, settings=settings) as rls_conn:
            # Citizen cannot forge supervisor/system status history entry
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                rls_conn.execute(
                    """
                    INSERT INTO app.grievance_status_history (
                        grievance_id, from_status, to_status,
                        changed_by_user_id, actor_kind, reason_code
                    ) VALUES (%s, 'SUBMITTED', 'RESOLVED', %s, 'supervisor', 'FORGED');
                    """,
                    (uuid.UUID(created["id"]), citizen_a),
                )

        with open_rls_transaction(citizen_a, settings=settings) as rls_conn:
            # Citizen cannot insert grievance with spoofed priority above category master policy
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                rls_conn.execute(
                    """
                    INSERT INTO app.grievances (
                        tracking_ref, citizen_user_id, category_id, department_id,
                        status, priority, is_sensitive, identity_hiding, auto_resolution_allowed,
                        title, public_summary
                    ) VALUES (
                        'LS-FORGED-0001', %s, 'C003', %s,
                        'SUBMITTED', 'CRITICAL', false, false, true,
                        'Attempted priority override', 'Summary'
                    );
                    """,
                    (citizen_a, uuid.UUID(water_cat["responsible_department_id"])),
                )
    finally:
        with psycopg.connect(MIGRATION_DB_URL) as cleanup_conn:
            with cleanup_conn.transaction():
                cleanup_conn.execute(
                    "DELETE FROM app.grievances WHERE citizen_user_id IN (%s, %s);",
                    (citizen_a, citizen_b),
                )
                cleanup_conn.execute(
                    "DELETE FROM auth.users WHERE id IN (%s, %s);",
                    (citizen_a, citizen_b),
                )
