"""Tests for P5 Evidence Redaction Workflow and BL-04 Security Boundaries."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import uuid
from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.features.officer_dashboard.schemas import StaffScopeItem
from app.main import create_app


def _make_client(user_id: uuid.UUID | None = None) -> TestClient:
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_project_ref="example",
            supabase_secret_key="test-server-secret",
        )
    )
    if user_id is not None:
        app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
            user_id=user_id,
            email="officer@nanded.gov.in",
        )
    return TestClient(app)


def _create_test_image_bytes(width: int = 400, height: int = 300) -> bytes:
    img = Image.new("RGB", (width, height), color=(200, 100, 50))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


class _FakeCursor:
    def __init__(
        self, rows: list[tuple[Any, ...]] | None = None, *, explode_insert: bool = False
    ) -> None:
        self._rows = rows or []
        self._explode_insert = explode_insert

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, sql: str, _params: object = None) -> None:
        if self._explode_insert and "INSERT INTO app.evidence_redaction_events" in sql:
            raise RuntimeError("DB failure during audit persist")

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows


class _FakeConn:
    def __init__(
        self, rows: list[tuple[Any, ...]] | None = None, *, explode_insert: bool = False
    ) -> None:
        self._rows = rows or []
        self._explode_insert = explode_insert

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self._rows, explode_insert=self._explode_insert)


def _staff_scope(
    *,
    role: str = "officer",
    department_id: uuid.UUID,
    jurisdiction_id: uuid.UUID | None,
) -> StaffScopeItem:
    return StaffScopeItem(
        assignment_id=uuid.uuid4(),
        role=role,  # type: ignore[arg-type]
        department_id=department_id,
        department_code="D001",
        department_name="Roads",
        jurisdiction_id=jurisdiction_id,
        jurisdiction_name="Nanded",
        is_active=True,
    )


def test_p5_unauthenticated_request_rejected_401() -> None:
    client = _make_client()
    res = client.post(
        "/api/v1/evidence/redact",
        json={
            "attachment_id": str(uuid.uuid4()),
            "reason": "Redacting faces",
            "bounding_boxes": [{"x": 10, "y": 10, "width": 50, "height": 50}],
        },
    )
    assert res.status_code == 401
    assert client.get(f"/api/v1/evidence/{uuid.uuid4()}/preview").status_code == 401
    assert client.get(f"/api/v1/evidence/{uuid.uuid4()}/redactions").status_code == 401


def test_p5_citizen_and_cross_scope_requests_rejected_403() -> None:
    user_id = uuid.uuid4()
    att_id = uuid.uuid4()
    g_id = uuid.uuid4()
    dept_water = uuid.uuid4()
    dept_roads = uuid.uuid4()
    jur_a = uuid.uuid4()
    client = _make_client(user_id)

    # 1. Citizen (no active staff assignment) -> 403 on redact, preview, history
    with (
        patch(
            "app.features.evidence_redaction.service.open_rls_transaction",
            lambda _uid, settings=None: contextlib.nullcontext(_FakeConn([])),
        ),
        patch(
            "app.features.evidence_redaction.service.resolve_staff_scopes",
            side_effect=HTTPException(status_code=403, detail="Staff required"),
        ),
    ):
        assert (
            client.post(
                "/api/v1/evidence/redact",
                json={
                    "attachment_id": str(att_id),
                    "reason": "Citizen spoof attempt",
                    "bounding_boxes": [{"x": 1, "y": 1, "width": 10, "height": 10}],
                    "image_base64": "AAAA",
                },
            ).status_code
            == 403
        )
        assert client.get(f"/api/v1/evidence/{att_id}/preview").status_code == 403
        assert client.get(f"/api/v1/evidence/{att_id}/redactions").status_code == 403

    # 2. Cross-department officer -> 403
    att_row = (
        att_id,
        g_id,
        "Greviance_uploads",
        f"cit/{g_id}/{att_id}.jpg",
        "a" * 64,
        "image/jpeg",
        "CITIZEN_AND_STAFF",
        dept_roads,
        jur_a,
        False,
        None,
    )
    with (
        patch(
            "app.features.evidence_redaction.service.open_rls_transaction",
            lambda _uid, settings=None: contextlib.nullcontext(_FakeConn([att_row])),
        ),
        patch(
            "app.features.evidence_redaction.service.resolve_staff_scopes",
            return_value=[_staff_scope(department_id=dept_water, jurisdiction_id=jur_a)],
        ),
    ):
        assert client.get(f"/api/v1/evidence/{att_id}/preview").status_code == 403


def test_p5_solid_black_blur_and_pixelate_redact_stored_attachment_and_log_audit() -> None:
    user_id = uuid.uuid4()
    att_id = uuid.uuid4()
    g_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    jur_id = uuid.uuid4()
    client = _make_client(user_id)

    raw_bytes = _create_test_image_bytes(400, 300)
    raw_sha = hashlib.sha256(raw_bytes).hexdigest()
    att_row = (
        att_id,
        g_id,
        "Greviance_uploads",
        f"cit/{g_id}/{att_id}.jpg",
        raw_sha,
        "image/jpeg",
        "CITIZEN_AND_STAFF",
        dept_id,
        jur_id,
        False,
        user_id,
    )
    scope = _staff_scope(role="officer", department_id=dept_id, jurisdiction_id=jur_id)
    uploaded: list[tuple[str, str, bytes]] = []

    def _fake_upload(
        *, settings: Any, bucket: str, object_key: str, data: bytes, content_type: str
    ) -> None:
        uploaded.append((bucket, object_key, data))

    with (
        patch(
            "app.features.evidence_redaction.service.open_rls_transaction",
            lambda _uid, settings=None: contextlib.nullcontext(_FakeConn([att_row])),
        ),
        patch(
            "app.features.evidence_redaction.service.resolve_staff_scopes",
            return_value=[scope],
        ),
        patch(
            "app.features.evidence_redaction.service.download_storage_object_server_side",
            return_value=raw_bytes,
        ),
        patch(
            "app.features.evidence_redaction.service.upload_storage_object_server_side",
            side_effect=_fake_upload,
        ),
    ):
        # Preview returns authoritative oriented dims
        preview_res = client.get(f"/api/v1/evidence/{att_id}/preview")
        assert preview_res.status_code == 200
        assert preview_res.json()["width"] == 400
        assert preview_res.json()["height"] == 300

        for style in ("SOLID_BLACK", "BLUR", "PIXELATE"):
            res = client.post(
                "/api/v1/evidence/redact",
                json={
                    "attachment_id": str(att_id),
                    "reason": f"Redact plate ({style})",
                    "redaction_style": style,
                    "bounding_boxes": [{"x": 50, "y": 50, "width": 100, "height": 80}],
                },
            )
            assert res.status_code == 200
            data = res.json()
            assert data["boxes_applied"] == 1
            assert data["storage_mode"] == "persisted"
            assert data["source_sha256"] == raw_sha
            redacted_bytes = base64.b64decode(data["redacted_image_base64"])
            with Image.open(io.BytesIO(redacted_bytes)) as check_img:
                assert check_img.size == (400, 300)

        assert len(uploaded) == 3

        # Out-of-bounds bounding box is strictly rejected (422) rather than clamping/skipping
        oob_res = client.post(
            "/api/v1/evidence/redact",
            json={
                "attachment_id": str(att_id),
                "reason": "Out of bounds box check",
                "bounding_boxes": [{"x": 380, "y": 50, "width": 100, "height": 40}],
            },
        )
        assert oob_res.status_code == 422


def test_p5_redaction_fails_closed_and_rolls_back_storage_if_audit_persist_fails() -> None:
    user_id = uuid.uuid4()
    att_id = uuid.uuid4()
    g_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    jur_id = uuid.uuid4()
    client = _make_client(user_id)

    raw_bytes = _create_test_image_bytes(300, 200)
    raw_sha = hashlib.sha256(raw_bytes).hexdigest()
    att_row = (
        att_id,
        g_id,
        "Greviance_uploads",
        f"cit/{g_id}/{att_id}.jpg",
        raw_sha,
        "image/jpeg",
        "CITIZEN_AND_STAFF",
        dept_id,
        jur_id,
        False,
        user_id,
    )
    conns = iter(
        [
            _FakeConn([att_row]),
            _FakeConn([], explode_insert=True),
        ]
    )
    deleted: list[str] = []

    with (
        patch(
            "app.features.evidence_redaction.service.open_rls_transaction",
            lambda _uid, settings=None: contextlib.nullcontext(next(conns)),
        ),
        patch(
            "app.features.evidence_redaction.service.resolve_staff_scopes",
            return_value=[_staff_scope(department_id=dept_id, jurisdiction_id=jur_id)],
        ),
        patch(
            "app.features.evidence_redaction.service.download_storage_object_server_side",
            return_value=raw_bytes,
        ),
        patch("app.features.evidence_redaction.service.upload_storage_object_server_side"),
        patch(
            "app.features.evidence_redaction.service.delete_storage_object_server_side",
            side_effect=lambda **kw: deleted.append(kw["object_key"]),
        ),
    ):
        res = client.post(
            "/api/v1/evidence/redact",
            json={
                "attachment_id": str(att_id),
                "reason": "Must fail closed if audit DB unavailable",
                "bounding_boxes": [{"x": 10, "y": 10, "width": 50, "height": 50}],
            },
        )
    assert res.status_code == 503
    assert len(deleted) == 1


def test_p5_list_redactions_returns_authorized_history() -> None:
    user_id = uuid.uuid4()
    att_id = uuid.uuid4()
    g_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    jur_id = uuid.uuid4()
    client = _make_client(user_id)

    att_row = (
        att_id,
        g_id,
        "Greviance_uploads",
        f"cit/{g_id}/{att_id}.jpg",
        "a" * 64,
        "image/jpeg",
        "CITIZEN_AND_STAFF",
        dept_id,
        jur_id,
        False,
        user_id,
    )
    hist_row = (
        uuid.uuid4(),
        att_id,
        user_id,
        "Hide plate",
        "SOLID_BLACK",
        1,
        "a" * 64,
        datetime.now(UTC),
    )

    class _SeqCursor:
        def __init__(self) -> None:
            self._idx = 0

        def __enter__(self) -> _SeqCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, _sql: str, _params: object = None) -> None:
            self._idx += 1

        def fetchone(self) -> tuple[Any, ...]:
            return att_row

        def fetchall(self) -> list[tuple[Any, ...]]:
            return [hist_row]

    class _SeqConn:
        def cursor(self) -> _SeqCursor:
            return _SeqCursor()

    with (
        patch(
            "app.features.evidence_redaction.service.open_rls_transaction",
            lambda _uid, settings=None: contextlib.nullcontext(_SeqConn()),
        ),
        patch(
            "app.features.evidence_redaction.service.resolve_staff_scopes",
            return_value=[_staff_scope(department_id=dept_id, jurisdiction_id=jur_id)],
        ),
    ):
        res = client.get(f"/api/v1/evidence/{att_id}/redactions")
    assert res.status_code == 200
    data = res.json()
    assert data["attachment_id"] == str(att_id)
    assert data["storage_mode"] == "persisted"
    assert len(data["events"]) == 1
