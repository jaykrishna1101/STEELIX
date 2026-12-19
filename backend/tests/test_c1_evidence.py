"""Comprehensive C1 evidence validation, EXIF stripping, API security, and rollback tests.

All tests execute with mocked Storage and mocked/in-memory DB sessions by default so
live Supabase buckets and tables remain completely untouched unless live integration
testing is explicitly configured after manual bucket/policy setup.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image

from app.core.auth import AuthenticatedCitizen, get_citizen_bearer_token, get_current_citizen
from app.core.config import Settings
from app.main import create_app
from app.services import evidence_service
from app.services.evidence_validation import (
    EvidenceValidationError,
    sanitize_display_filename,
    validate_evidence_payload,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
STORAGE_RLS_SQL = REPO_ROOT / "supabase" / "policies" / "c1_grievance_evidence_storage_rls.sql"
MIGRATION_SQL = REPO_ROOT / "supabase" / "migrations" / "20261129000100_c1_evidence_attachments.sql"

DEFAULT_ALLOWED = ["image/jpeg", "image/png", "image/webp", "application/pdf"]


def _make_jpeg_with_exif_gps() -> bytes:
    img = Image.new("RGB", (32, 32), color=(24, 96, 180))
    exif = Image.Exif()
    exif[0x010F] = "DemoPhoneMaker"
    exif[0x0110] = "DemoCameraModel"
    # GPSInfo IFD pointer / tag using floats accepted by Pillow's TIFF rational encoder
    exif[0x8825] = {1: "N", 2: (19.0, 8.0, 17.0), 3: "E", 4: (77.0, 19.0, 15.0)}
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


def _make_png() -> bytes:
    img = Image.new("RGBA", (24, 24), color=(15, 41, 66, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_webp() -> bytes:
    img = Image.new("RGB", (24, 24), color=(29, 78, 216))
    buf = io.BytesIO()
    img.save(buf, format="WEBP")
    return buf.getvalue()


def _make_minimal_pdf() -> bytes:
    return (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [] /Count 0 >> endobj\n"
        b"trailer << /Root 1 0 R >>\n%%EOF\n"
    )


class _InMemoryStorageGateway:
    """Thread-safe test Storage double tracking uploads, deletes, tokens, and failures."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], dict[str, Any]] = {}
        self.fail_upload_exc: Exception | None = None
        self.fail_signed_exc: Exception | None = None

    def upload_object(
        self,
        *,
        bucket: str,
        object_key: str,
        data: bytes,
        content_type: str,
        citizen_token: str,
    ) -> None:
        if self.fail_upload_exc is not None:
            raise self.fail_upload_exc
        if (bucket, object_key) in self.objects:
            raise AssertionError("Conflicting object key generated unexpectedly.")
        self.objects[(bucket, object_key)] = {
            "data": data,
            "content_type": content_type,
            "token": citizen_token,
        }

    def download_object(
        self,
        *,
        bucket: str,
        object_key: str,
        citizen_token: str,
    ) -> bytes:
        if (bucket, object_key) not in self.objects:
            raise HTTPException(
                status_code=404,
                detail="Evidence file not found in storage.",
            )
        return bytes(self.objects[(bucket, object_key)]["data"])

    def create_signed_url(
        self,
        *,
        bucket: str,
        object_key: str,
        expires_in_seconds: int,
        citizen_token: str,
    ) -> str:
        if self.fail_signed_exc is not None:
            raise self.fail_signed_exc
        if (bucket, object_key) not in self.objects:
            raise AssertionError("Signed URL requested for missing object.")
        return (
            f"https://example.supabase.co/storage/v1/object/sign/{bucket}/{object_key}"
            f"?token=signed-{expires_in_seconds}&actor={citizen_token}"
        )

    def delete_object(
        self,
        *,
        bucket: str,
        object_key: str,
        citizen_token: str,
    ) -> None:
        self.objects.pop((bucket, object_key), None)


class _FakeDbStore:
    """In-memory relational double enforcing grievance ownership and attachment state."""

    def __init__(self, citizen_a: uuid.UUID, citizen_b: uuid.UUID) -> None:
        self.grievance_a_id = uuid.uuid4()
        self.grievance_b_id = uuid.uuid4()
        self.grievances: dict[uuid.UUID, uuid.UUID] = {
            self.grievance_a_id: citizen_a,
            self.grievance_b_id: citizen_b,
        }
        self.attachments: list[dict[str, Any]] = []
        self.fail_insert_once = False

    def make_open_rls_cm(self):
        store = self

        class _CursorResult:
            def __init__(self, rows: list[tuple[Any, ...]]) -> None:
                self._rows = rows

            def fetchone(self) -> tuple[Any, ...] | None:
                return self._rows[0] if self._rows else None

            def fetchall(self) -> list[tuple[Any, ...]]:
                return list(self._rows)

        class _Conn:
            def __init__(self, actor_id: uuid.UUID) -> None:
                self.actor_id = actor_id

            def __enter__(self) -> _Conn:
                return self

            def __exit__(self, *_args: object) -> None:
                return None

            def execute(self, sql: str, params: tuple[Any, ...] = ()) -> _CursorResult:
                norm = " ".join(sql.split()).upper()
                if "INFORMATION_SCHEMA.COLUMNS" in norm and "EXIF_STRIPPED" in norm:
                    return _CursorResult([(True,)])

                if norm.startswith(
                    "SELECT ID FROM APP.GRIEVANCES WHERE ID = %S AND CITIZEN_USER_ID"
                ):
                    gid, uid = params
                    owner = store.grievances.get(gid)
                    return _CursorResult([(gid,)] if owner == uid else [])

                if (
                    "FROM APP.GRIEVANCE_ATTACHMENTS WHERE GRIEVANCE_ID = %S AND DELETED_AT IS NULL"
                    in norm
                ):
                    gid = params[0]
                    active = [
                        a
                        for a in store.attachments
                        if a["grievance_id"] == gid and a["deleted_at"] is None
                    ]
                    if "SELECT SHA256" in norm:
                        return _CursorResult([(a["sha256"],) for a in active])
                    return _CursorResult(
                        [
                            (
                                a["id"],
                                a["grievance_id"],
                                a["original_filename"],
                                a["verified_mime_type"],
                                a["file_size_bytes"],
                                a["sha256"],
                                a["scan_status"],
                                a["visibility"],
                                a["declared_mime_type"],
                                a["created_at"],
                            )
                            for a in active
                        ]
                    )

                if norm.startswith("INSERT INTO APP.GRIEVANCE_ATTACHMENTS"):
                    if store.fail_insert_once:
                        store.fail_insert_once = False
                        raise RuntimeError("Simulated DB commit failure")
                    row = {
                        "id": uuid.uuid4(),
                        "grievance_id": params[0],
                        "uploaded_by": params[1],
                        "storage_bucket": params[2],
                        "storage_object_key": params[3],
                        "original_filename": params[4],
                        "declared_mime_type": params[5],
                        "verified_mime_type": params[6],
                        "file_size_bytes": params[7],
                        "sha256": params[8],
                        "exif_stripped": params[9] if len(params) > 9 else False,
                        "scan_status": "SCAN_UNAVAILABLE",
                        "visibility": "CASE_RESTRICTED",
                        "deleted_at": None,
                        "created_at": datetime.now(UTC),
                    }
                    store.attachments.append(row)
                    return _CursorResult(
                        [
                            (
                                row["id"],
                                row["grievance_id"],
                                row["original_filename"],
                                row["verified_mime_type"],
                                row["file_size_bytes"],
                                row["sha256"],
                                row["scan_status"],
                                row["visibility"],
                                row["declared_mime_type"],
                                row["created_at"],
                                row["exif_stripped"],
                            )
                        ]
                    )

                if (
                    "JOIN APP.GRIEVANCES G ON G.ID = A.GRIEVANCE_ID" in norm
                    and "A.STORAGE_OBJECT_KEY" in norm
                ):
                    if len(params) == 3:
                        att_id, gid, uid = params
                        match = next(
                            (
                                a
                                for a in store.attachments
                                if a["id"] == att_id
                                and a["grievance_id"] == gid
                                and a["deleted_at"] is None
                                and store.grievances.get(gid) == uid
                            ),
                            None,
                        )
                        if not match:
                            return _CursorResult([])
                        return _CursorResult(
                            [
                                (
                                    match["id"],
                                    match["storage_bucket"],
                                    match["storage_object_key"],
                                    match["original_filename"],
                                    match["verified_mime_type"],
                                )
                            ]
                        )
                    att_id, gid, up_uid, owner_uid = params
                    match = next(
                        (
                            a
                            for a in store.attachments
                            if a["id"] == att_id
                            and a["grievance_id"] == gid
                            and a["uploaded_by"] == up_uid
                            and a["deleted_at"] is None
                            and store.grievances.get(gid) == owner_uid
                        ),
                        None,
                    )
                    if not match:
                        return _CursorResult([])
                    return _CursorResult(
                        [(match["id"], match["storage_bucket"], match["storage_object_key"])]
                    )

                if norm.startswith("UPDATE APP.GRIEVANCE_ATTACHMENTS SET DELETED_AT = NOW()"):
                    att_id, gid, uid = params
                    match = next(
                        (
                            a
                            for a in store.attachments
                            if a["id"] == att_id
                            and a["grievance_id"] == gid
                            and a["uploaded_by"] == uid
                            and a["deleted_at"] is None
                        ),
                        None,
                    )
                    if not match:
                        return _CursorResult([])
                    match["deleted_at"] = datetime.now(UTC)
                    return _CursorResult([(match["id"],)])

                raise AssertionError(f"Unhandled SQL in test double: {norm}")

        def _open_rls(user_id: uuid.UUID, **_kwargs: Any) -> _Conn:
            return _Conn(user_id)

        return _open_rls


def test_valid_jpeg_png_webp_pdf_validation_and_exif_stripping() -> None:
    """Valid JPEG (EXIF stripped), PNG, WebP, and PDF validate cleanly with unique keys."""
    uid = uuid.uuid4()
    gid = uuid.uuid4()

    jpeg_with_gps = _make_jpeg_with_exif_gps()
    with Image.open(io.BytesIO(jpeg_with_gps)) as before:
        assert len(before.getexif()) > 0

    for fname, mime, raw, expect_strip in [
        ("damaged road.jpg", "image/jpeg", jpeg_with_gps, True),
        ("drain_photo.png", "image/png", _make_png(), True),
        ("street_light.webp", "image/webp", _make_webp(), True),
        ("notice_scan.pdf", "application/pdf", _make_minimal_pdf(), False),
    ]:
        res = validate_evidence_payload(
            raw_bytes=raw,
            raw_filename=fname,
            declared_mime_type=mime,
            user_id=uid,
            grievance_id=gid,
            allowed_mime_types=DEFAULT_ALLOWED,
            max_file_size_mb=10,
        )
        assert res.verified_mime_type == mime
        assert res.exif_stripped is expect_strip
        assert res.sha256 == hashlib.sha256(res.sanitized_bytes).hexdigest()
        assert res.storage_object_key.startswith(f"{uid}/{gid}/")
        assert fname not in res.storage_object_key
        if mime == "image/jpeg":
            with Image.open(io.BytesIO(res.sanitized_bytes)) as after:
                assert len(after.getexif()) == 0


def test_rejects_unsupported_spoofed_oversized_and_traversal_inputs() -> None:
    """Unsupported types, spoofed signatures, >10MB files & path traversals are rejected."""
    uid = uuid.uuid4()
    gid = uuid.uuid4()

    # Path traversal & invalid filenames
    for bad_name in [
        "../secret.jpg",
        "dir/evil.png",
        "dir\\evil.pdf",
        ".hidden.jpg",
        "bad\x00name.jpg",
        "noextension",
        "payload.exe",
        "vector.svg",
        "note.txt",
        "page.html",
    ]:
        with pytest.raises(EvidenceValidationError):
            sanitize_display_filename(bad_name)

    # Spoofed extension / mismatched content signature (PNG bytes disguised as .pdf / .jpg)
    for fname, mime, payload in [
        ("fake.pdf", "application/pdf", _make_png()),
        ("fake.jpg", "image/jpeg", _make_minimal_pdf()),
        ("script.jpg", "image/jpeg", b"<html><script>alert(1)</script></html>"),
        ("broken.png", "image/png", b"\x89PNG\r\n\x1a\nCORRUPTED"),
        ("truncated.pdf", "application/pdf", b"%PDF-1.4\ntruncated-without-eof"),
        ("empty.jpg", "image/jpeg", b""),
        ("huge.pdf", "application/pdf", b"%PDF-1.4\n" + (b"0" * (10 * 1024 * 1024)) + b"\n%%EOF"),
    ]:
        with pytest.raises(EvidenceValidationError):
            validate_evidence_payload(
                raw_bytes=payload,
                raw_filename=fname,
                declared_mime_type=mime,
                user_id=uid,
                grievance_id=gid,
                allowed_mime_types=DEFAULT_ALLOWED,
                max_file_size_mb=10,
            )


def test_evidence_endpoints_auth_ownership_compensation_and_signed_urls() -> None:
    """API enforces 401/404 ownership, compensates failed DB commits, signed URLs & deletes."""
    citizen_a = uuid.uuid4()
    citizen_b = uuid.uuid4()
    actor_state = {
        "user": AuthenticatedCitizen(user_id=citizen_a, email="a@example.org"),
        "tok": "jwt-a",
    }

    store = _FakeDbStore(citizen_a, citizen_b)
    gateway = _InMemoryStorageGateway()

    settings = Settings(
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_project_ref="example",
        supabase_publishable_key="anon-pub-key",
        database_url="postgresql://unused",
    )
    app = create_app(settings)

    # 1. Unauthenticated caller gets 401 across all evidence routes
    anon_client = TestClient(app)
    for method, url in [
        ("GET", f"/api/v1/grievances/{store.grievance_a_id}/evidence"),
        ("POST", f"/api/v1/grievances/{store.grievance_a_id}/evidence"),
        ("POST", f"/api/v1/grievances/{store.grievance_a_id}/evidence/{uuid.uuid4()}/signed-url"),
        ("DELETE", f"/api/v1/grievances/{store.grievance_a_id}/evidence/{uuid.uuid4()}"),
    ]:
        assert anon_client.request(method, url).status_code == 401

    app.dependency_overrides[get_current_citizen] = lambda: actor_state["user"]
    app.dependency_overrides[get_citizen_bearer_token] = lambda: actor_state["tok"]
    from app.api.v1 import citizen as citizen_router

    app.dependency_overrides[citizen_router._storage_gateway_dep] = lambda: gateway
    client = TestClient(app)

    with patch.object(evidence_service, "open_rls_transaction", store.make_open_rls_cm()):
        # 2. Citizen A uploads valid JPEG with EXIF GPS -> stripped, stored, SCAN_UNAVAILABLE
        up_res = client.post(
            f"/api/v1/grievances/{store.grievance_a_id}/evidence",
            files={"file": ("photo 1.jpg", _make_jpeg_with_exif_gps(), "image/jpeg")},
        )
        assert up_res.status_code == 201
        att = up_res.json()
        assert att["verified_mime_type"] == "image/jpeg"
        assert att["scan_status"] == "SCAN_UNAVAILABLE"
        assert att["exif_stripped"] is True
        assert len(gateway.objects) == 1

        # 3. Duplicate upload rejected cleanly (409) without duplicating Storage object
        dup_res = client.post(
            f"/api/v1/grievances/{store.grievance_a_id}/evidence",
            files={"file": ("duplicate.jpg", _make_jpeg_with_exif_gps(), "image/jpeg")},
        )
        assert dup_res.status_code == 409
        assert len(gateway.objects) == 1

        # 4. Failed / interrupted Storage upload writes zero DB metadata
        gateway.fail_upload_exc = evidence_service.HTTPException(
            status_code=503, detail="Interrupted"
        )
        fail_res = client.post(
            f"/api/v1/grievances/{store.grievance_a_id}/evidence",
            files={"file": ("doc.pdf", _make_minimal_pdf(), "application/pdf")},
        )
        assert fail_res.status_code == 503
        assert len(store.attachments) == 1
        assert len(gateway.objects) == 1
        gateway.fail_upload_exc = None

        # 5. DB commit failure triggers compensating Storage object cleanup
        store.fail_insert_once = True
        rollback_res = client.post(
            f"/api/v1/grievances/{store.grievance_a_id}/evidence",
            files={"file": ("doc.pdf", _make_minimal_pdf(), "application/pdf")},
        )
        assert rollback_res.status_code == 500
        assert len(store.attachments) == 1
        assert len(gateway.objects) == 1

        # 6. Citizen A obtains short-lived signed URL (no public URL)
        sign_res = client.post(
            f"/api/v1/grievances/{store.grievance_a_id}/evidence/{att['id']}/signed-url"
        )
        assert sign_res.status_code == 200
        sign_body = sign_res.json()
        assert "/object/sign/Greviance_uploads/" in sign_body["signed_url"]
        assert "/object/public/" not in sign_body["signed_url"]
        assert sign_body["expires_in_seconds"] == 60

        # 7. Cross-user isolation: Citizen B cannot attach, list, sign, or delete Citizen A's files
        actor_state["user"] = AuthenticatedCitizen(user_id=citizen_b, email="b@example.org")
        actor_state["tok"] = "jwt-b"
        assert (
            client.post(
                f"/api/v1/grievances/{store.grievance_a_id}/evidence",
                files={"file": ("doc.pdf", _make_minimal_pdf(), "application/pdf")},
            ).status_code
            == 404
        )
        assert client.get(f"/api/v1/grievances/{store.grievance_a_id}/evidence").status_code == 404
        assert (
            client.post(
                f"/api/v1/grievances/{store.grievance_a_id}/evidence/{att['id']}/signed-url"
            ).status_code
            == 404
        )
        assert (
            client.delete(
                f"/api/v1/grievances/{store.grievance_a_id}/evidence/{att['id']}"
            ).status_code
            == 404
        )
        assert len(gateway.objects) == 1

        # 8. Citizen A deletes their own attachment -> Storage object + DB row cleaned up
        actor_state["user"] = AuthenticatedCitizen(user_id=citizen_a, email="a@example.org")
        actor_state["tok"] = "jwt-a"
        del_res = client.delete(f"/api/v1/grievances/{store.grievance_a_id}/evidence/{att['id']}")
        assert del_res.status_code == 204
        assert len(gateway.objects) == 0
        assert client.get(f"/api/v1/grievances/{store.grievance_a_id}/evidence").json() == []


def test_supabase_storage_gateway_uses_citizen_jwt_never_service_role() -> None:
    """SupabaseStorageGateway sends citizen JWT + publishable apikey and rejects 403 RLS denial."""
    settings = Settings(
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_project_ref="example",
        supabase_publishable_key="pub-key-only",
        supabase_secret_key="should-never-be-sent",
    )
    gw = evidence_service.SupabaseStorageGateway(settings)

    captured: list[dict[str, Any]] = []

    def _fake_post(url: str, headers: dict[str, str], **kwargs: Any) -> httpx.Response:
        captured.append({"url": url, "headers": headers, **kwargs})
        assert headers["apikey"] == "pub-key-only"
        assert headers["Authorization"] == "Bearer citizen-jwt-123"
        assert "should-never-be-sent" not in str(headers)
        return httpx.Response(403, json={"error": "new row violates row-level security policy"})

    with patch("app.services.evidence_service.httpx.post", side_effect=_fake_post):
        with pytest.raises(evidence_service.HTTPException) as exc_info:
            gw.upload_object(
                bucket="Greviance_uploads",
                object_key="u/g/file.jpg",
                data=b"abc",
                content_type="image/jpeg",
                citizen_token="citizen-jwt-123",
            )
    assert exc_info.value.status_code == 403
    assert len(captured) == 1


def test_storage_rls_and_migration_sql_enforce_dual_ownership() -> None:
    """Prepared SQL migration & Storage RLS policies verify user folder + grievance ownership."""
    assert Settings().evidence_storage_bucket == "Greviance_uploads"

    storage_sql = STORAGE_RLS_SQL.read_text(encoding="utf-8")
    assert "bucket_id = 'Greviance_uploads'" in storage_sql
    assert "(storage.foldername(name))[1] = auth.uid()::text" in storage_sql
    assert "app.storage_citizen_owns_grievance((storage.foldername(name))[2])" in storage_sql
    assert "c1_evidence_owner_select" in storage_sql
    assert "assigned_officer_id" not in storage_sql
    assert r"^[0-9a-f-]+/[0-9a-f-]+/[0-9a-f-]+\.(jpg|png|webp|pdf)$" in storage_sql
    assert re.search(r"FOR INSERT\s+TO authenticated", storage_sql)
    assert re.search(r"FOR SELECT\s+TO authenticated", storage_sql)
    assert re.search(r"FOR DELETE\s+TO authenticated", storage_sql)

    mig_sql = MIGRATION_SQL.read_text(encoding="utf-8")
    assert "GRANT UPDATE (deleted_at) ON app.grievance_attachments TO authenticated" in mig_sql
    assert "grievance_attachments_citizen_soft_delete" in mig_sql
    assert "CREATE OR REPLACE FUNCTION app.storage_citizen_owns_grievance" in mig_sql
    assert "SECURITY DEFINER" in mig_sql
    assert "g.citizen_user_id = auth.uid()" in mig_sql
    assert "DROP FUNCTION IF EXISTS app.storage_citizen_owns_grievance(text);" in mig_sql


def test_c1_dependencies_present_in_pyproject_and_lockfile() -> None:
    """Ensure C1 runtime packages (`pillow`, `python-multipart`) exist in manifest & lockfile."""
    pyproject = (REPO_ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8")
    lockfile = (REPO_ROOT / "backend" / "requirements.lock").read_text(encoding="utf-8")
    assert '"pillow' in pyproject
    assert '"python-multipart' in pyproject
    assert "pillow==" in lockfile
    assert "python-multipart==" in lockfile


@pytest.mark.skipif(
    os.environ.get("LOKSUNO_RUN_LIVE_EVIDENCE_TEST") != "1",
    reason=(
        "Hosted live Supabase upload test skipped: manual bucket `Greviance_uploads`, "
        "Storage RLS SQL, and DB migration require owner setup before live verification."
    ),
)
def test_live_hosted_supabase_evidence_roundtrip() -> None:
    """Placeholder live integration gate once manual bucket & policies are verified."""
    raise AssertionError("Configure authenticated test user JWT + LOKSUNO_RUN_LIVE_EVIDENCE_TEST=1")
