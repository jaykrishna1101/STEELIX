"""API and RLS contract tests for O1 Officer Dashboard Foundation."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app


class _FakeCursor:
    def __init__(self, responses: list[object]) -> None:
        self._responses = responses
        self._current: object = None

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def execute(self, _sql: str, _params: object = None) -> None:
        if self._responses:
            self._current = self._responses.pop(0)
        else:
            self._current = []

    def fetchall(self) -> list[tuple[object, ...]]:
        if isinstance(self._current, list):
            return self._current
        return []

    def fetchone(self) -> tuple[object, ...] | None:
        if isinstance(self._current, tuple):
            return self._current
        return None


class _FakeConnection:
    def __init__(self, responses: list[object]) -> None:
        self._responses = list(responses)

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self._responses)

    def execute(self, _sql: str, _params: object = None) -> _FakeCursor:
        cur = _FakeCursor(self._responses)
        cur.execute(_sql, _params)
        return cur


def _make_client(actor_id: uuid.UUID, email: str = "officer@nanded.gov.in") -> TestClient:
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_project_ref="example",
        )
    )
    app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
        user_id=actor_id,
        email=email,
    )
    return TestClient(app)


def test_o1_unauthenticated_requests_rejected_401() -> None:
    """All O1 endpoints require an authenticated JWT."""
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_project_ref="example",
        )
    )
    client = TestClient(app)
    for path in (
        "/api/v1/officer/me",
        "/api/v1/officer/assigned-cases",
        "/api/v1/officer/grievances/LS-2026-ABCDEF12",
    ):
        res = client.get(path)
        assert res.status_code == 401


def test_o1_citizen_without_staff_assignment_rejected_403() -> None:
    """Citizen callers without active staff assignments receive HTTP 403."""
    actor_id = uuid.uuid4()
    client = _make_client(actor_id, email="citizen@example.com")

    @contextmanager
    def _fake_rls(_uid: uuid.UUID, settings: Settings | None = None) -> Iterator[_FakeConnection]:
        yield _FakeConnection([[]])

    with patch("app.features.officer_dashboard.service.open_rls_transaction", _fake_rls):
        assert client.get("/api/v1/officer/me").status_code == 403
        assert client.get("/api/v1/officer/assigned-cases").status_code == 403
        assert client.get("/api/v1/officer/grievances/LS-2026-ABCDEF12").status_code == 403


def test_o1_officer_context_and_assigned_cases_projection() -> None:
    """Active officer sees role scope, counts, and assigned cases without citizen PII."""
    actor_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    taluka_id = uuid.uuid4()
    assignment_id = uuid.uuid4()
    grievance_id = uuid.uuid4()
    now = datetime.now(UTC)
    due_at = now + timedelta(days=2)

    client = _make_client(actor_id)
    scope_rows = [
        (
            assignment_id,
            "officer",
            dept_id,
            "WATER_SUPPLY",
            "Water Supply Department",
            taluka_id,
            "Nanded",
            True,
        )
    ]

    @contextmanager
    def _fake_me_rls(
        _uid: uuid.UUID, settings: Settings | None = None
    ) -> Iterator[_FakeConnection]:
        yield _FakeConnection([scope_rows, ("Officer Deshmukh",), (4, 1)])

    with patch("app.features.officer_dashboard.service.open_rls_transaction", _fake_me_rls):
        res_me = client.get("/api/v1/officer/me")

    assert res_me.status_code == 200
    body_me = res_me.json()
    assert body_me["primary_role"] == "officer"
    assert body_me["display_name"] == "Officer Deshmukh"
    assert body_me["assigned_open_count"] == 4
    assert body_me["assigned_overdue_count"] == 1
    assert body_me["assignments"][0]["department_name"] == "Water Supply Department"

    case_rows = [
        (
            grievance_id,
            "LS-2026-WATER001",
            "Main pipeline leak near Vazirabad",
            "IN_PROGRESS",
            "HIGH",
            "Burst Water Main",
            dept_id,
            "Water Supply Department",
            taluka_id,
            "Nanded",
            "Vazirabad",
            False,
            False,
            due_at,
            None,
            now,
        )
    ]

    @contextmanager
    def _fake_cases_rls(
        _uid: uuid.UUID, settings: Settings | None = None
    ) -> Iterator[_FakeConnection]:
        yield _FakeConnection([scope_rows, (1,), case_rows])

    with patch("app.features.officer_dashboard.service.open_rls_transaction", _fake_cases_rls):
        res_cases = client.get("/api/v1/officer/assigned-cases?status=IN_PROGRESS&q=Vazirabad")

    assert res_cases.status_code == 200
    body_cases = res_cases.json()
    assert body_cases["total"] == 1
    item = body_cases["items"][0]
    assert item["tracking_ref"] == "LS-2026-WATER001"
    assert item["status_label"] == "In Progress"
    assert "citizen_email" not in item


def test_o1_sensitive_identity_hiding_redacts_private_details() -> None:
    """When identity_hiding=True, private details remain withheld even if assigned."""
    actor_id = uuid.uuid4()
    grievance_id = uuid.uuid4()
    cat_id = "CAT-SOC-01"
    dept_id = uuid.uuid4()
    taluka_id = uuid.uuid4()
    now = datetime.now(UTC)
    client = _make_client(actor_id)

    scope_rows = [
        (uuid.uuid4(), "officer", dept_id, "SOCIAL", "Social Welfare", taluka_id, "Nanded", True)
    ]
    detail_row = (
        grievance_id,
        "LS-2026-SENS001",
        "Protected complaint",
        "Confidential details",
        "ASSIGNED",
        "CRITICAL",
        2,
        cat_id,
        "Harassment Redressal",
        "Workplace",
        dept_id,
        "Social Welfare",
        taluka_id,
        "Nanded",
        "CIDCO",
        actor_id,
        True,
        True,
        now + timedelta(hours=24),
        now + timedelta(hours=4),
        now,
        now,
        None,
        None,
    )

    @contextmanager
    def _fake_detail_rls(
        _uid: uuid.UUID, settings: Settings | None = None
    ) -> Iterator[_FakeConnection]:
        yield _FakeConnection([scope_rows, detail_row])

    with patch("app.features.officer_dashboard.service.open_rls_transaction", _fake_detail_rls):
        res = client.get("/api/v1/officer/grievances/LS-2026-SENS001")

    assert res.status_code == 200
    data = res.json()
    assert data["is_sensitive"] is True
    assert data["identity_hiding"] is True
    assert data["private_details"] is None


def test_o1_missing_grievance_returns_404() -> None:
    """Non-existent or out-of-scope grievances return 404."""
    actor_id = uuid.uuid4()
    client = _make_client(actor_id)
    scope_rows = [
        (uuid.uuid4(), "officer", uuid.uuid4(), "ROADS", "Public Works", None, None, True)
    ]

    @contextmanager
    def _fake_404_rls(
        _uid: uuid.UUID, settings: Settings | None = None
    ) -> Iterator[_FakeConnection]:
        yield _FakeConnection([scope_rows, None])

    with patch("app.features.officer_dashboard.service.open_rls_transaction", _fake_404_rls):
        res = client.get("/api/v1/officer/grievances/LS-2026-NOTFOUND")

    assert res.status_code == 404


def test_o1_officer_attachment_list_and_server_side_vision_analyse() -> None:
    """Authorized officers can list & inspect attachments server-side; citizens get 403."""
    import io

    from PIL import Image

    from app.features.ai_case.contracts import EvidenceAnalysisResult

    actor_id = uuid.uuid4()
    grievance_id = uuid.uuid4()
    attachment_id = uuid.uuid4()
    client = _make_client(actor_id)
    scope_rows = [
        (uuid.uuid4(), "officer", uuid.uuid4(), "WATER", "Water Supply", None, None, True)
    ]

    buf = io.BytesIO()
    Image.new("RGB", (320, 240), color=(40, 120, 200)).save(buf, format="PNG")
    png_bytes = buf.getvalue()

    @contextmanager
    def _fake_non_staff_rls(
        _uid: uuid.UUID, settings: Settings | None = None
    ) -> Iterator[_FakeConnection]:
        yield _FakeConnection([[]])

    with patch("app.features.officer_dashboard.service.open_rls_transaction", _fake_non_staff_rls):
        forbidden = client.post(
            f"/api/v1/officer/grievances/LS-2026-WATER01/attachments/{attachment_id}/analyse"
        )
    assert forbidden.status_code == 403

    @contextmanager
    def _fake_list_rls(
        _uid: uuid.UUID, settings: Settings | None = None
    ) -> Iterator[_FakeConnection]:
        yield _FakeConnection([scope_rows, (grievance_id, "Pipe leak", "Water pipe leaking")])

    @contextmanager
    def _fake_list_svc(
        settings: Settings | None = None, *, actor_user_id: uuid.UUID | None = None
    ) -> Iterator[_FakeConnection]:
        _ = (settings, actor_user_id)
        att_rows = [
            (
                attachment_id,
                grievance_id,
                "leak.png",
                "image/png",
                len(png_bytes),
                "a" * 64,
                "CLEAN",
                "CASE_RESTRICTED",
                "image/png",
                datetime(2026, 12, 8, tzinfo=UTC),
            )
        ]
        yield _FakeConnection([att_rows])

    with (
        patch("app.features.officer_dashboard.service.open_rls_transaction", _fake_list_rls),
        patch(
            "app.features.officer_dashboard.service.open_backend_service_transaction",
            _fake_list_svc,
        ),
    ):
        listed = client.get("/api/v1/officer/grievances/LS-2026-WATER01/attachments")
    assert listed.status_code == 200
    assert listed.json()[0]["original_filename"] == "leak.png"

    @contextmanager
    def _fake_analyse_rls(
        _uid: uuid.UUID, settings: Settings | None = None
    ) -> Iterator[_FakeConnection]:
        yield _FakeConnection([scope_rows, (grievance_id, "Pipe leak", "Water pipe leaking")])

    @contextmanager
    def _fake_analyse_svc(
        settings: Settings | None = None, *, actor_user_id: uuid.UUID | None = None
    ) -> Iterator[_FakeConnection]:
        _ = (settings, actor_user_id)
        yield _FakeConnection(
            [
                (
                    attachment_id,
                    "leak.png",
                    "image/png",
                    len(png_bytes),
                    "Greviance_uploads",
                    f"{actor_id}/{grievance_id}/{attachment_id}.png",
                    "CASE_RESTRICTED",
                )
            ]
        )

    fake_result = EvidenceAnalysisResult(
        evidence_id=str(attachment_id),
        mime_type="image/png",
        visible_observations=[],
        issue_characteristics=["water_pipeline_leak"],
        relevance_hint="Photo matches reported water pipe leak.",
        quality_feedback=None,
        confidence=0.82,
        confidence_band="high",
        is_official_verification=False,
        uncertainty_notes=[],
    )

    with (
        patch("app.features.officer_dashboard.service.open_rls_transaction", _fake_analyse_rls),
        patch(
            "app.features.officer_dashboard.service.open_backend_service_transaction",
            _fake_analyse_svc,
        ),
        patch(
            "app.features.officer_dashboard.service.download_storage_object_server_side",
            return_value=png_bytes,
        ),
        patch(
            "app.features.officer_dashboard.service.inspect_stored_grievance_attachment",
            return_value=fake_result,
        ) as inspect_mock,
    ):
        analysed = client.post(
            f"/api/v1/officer/grievances/LS-2026-WATER01/attachments/{attachment_id}/analyse"
        )
    assert analysed.status_code == 200
    assert analysed.json()["issue_characteristics"] == ["water_pipeline_leak"]
    assert inspect_mock.call_args.kwargs["raw_bytes"] == png_bytes
