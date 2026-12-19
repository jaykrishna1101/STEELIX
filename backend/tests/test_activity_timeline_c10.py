"""Unit and API security tests for LS-206 C10 citizen activity timeline."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.features.activity_timeline.schemas import (
    CitizenActivityEventItem,
    CitizenActivityTimelineResponse,
    sanitize_timeline_details,
)
from app.features.activity_timeline.service import get_citizen_activity_timeline
from app.main import create_app


def test_timeline_endpoint_requires_authentication() -> None:
    """Unauthenticated callers must receive 401."""
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_project_ref="example",
        )
    )
    client = TestClient(app)
    assert client.get("/api/v1/grievances/LS-2026-TL001/timeline").status_code == 401


def test_sanitize_timeline_details_drops_internal_notes_and_pii() -> None:
    """Internal officer notes, PII, and tokens must never appear in citizen details."""
    cleaned = sanitize_timeline_details(
        {
            "tracking_ref": "LS-2026-TL001",
            "language": "mr",
            "internal_note": "Suspected duplicate of VIP case",
            "officer_note": "Call citizen privately",
            "private_comment": "Hidden",
            "email": "officer@example.com",
            "exact_point": "19.15,77.30",
        }
    )
    assert cleaned == {"tracking_ref": "LS-2026-TL001", "language": "mr"}


def test_timeline_filters_out_internal_notes_and_deduplicates_submission() -> None:
    """Service excludes non-allowlisted internal audit events and deduplicates submission."""
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="c@example.com")
    g_id = uuid.uuid4()
    t0 = datetime(2026, 11, 30, 8, 0, 0, tzinfo=UTC)
    t1 = t0 + timedelta(minutes=5)
    t2 = t0 + timedelta(minutes=10)

    fake_conn = MagicMock()
    g_cur = MagicMock()
    g_cur.fetchone.return_value = (g_id, "LS-2026-TL001", "IN_PROGRESS")

    hist_cur = MagicMock()
    hist_cur.fetchall.return_value = [
        (
            uuid.uuid4(),
            "SUBMITTED",
            "citizen",
            "CITIZEN_SUBMITTED",
            "Grievance submitted via LokSuno citizen portal.",
            t0,
        ),
        (
            uuid.uuid4(),
            "IN_PROGRESS",
            "officer",
            "OFFICER_STARTED",
            "Assigned department review started.",
            t2,
        ),
    ]

    audit_cur = MagicMock()
    audit_cur.fetchall.return_value = [
        # Duplicate submission audit row -> should be suppressed
        (
            uuid.uuid4(),
            "citizen",
            "GRIEVANCE_SUBMITTED",
            "SUCCEEDED",
            {"tracking_ref": "LS-2026-TL001"},
            t0,
        ),
        # Internal note audit row -> must NEVER be exposed to citizen
        (
            uuid.uuid4(),
            "officer",
            "INTERNAL_OFFICER_NOTE_ADDED",
            "SUCCEEDED",
            {"internal_note": "Secret officer investigation note"},
            t1,
        ),
        # Failed attempt -> should not appear
        (
            uuid.uuid4(),
            "citizen",
            "RECEIPT_DOWNLOADED",
            "FAILED",
            {"tracking_ref": "LS-2026-TL001"},
            t1,
        ),
        # Allowed citizen milestone -> should appear with sanitized details
        (
            uuid.uuid4(),
            "citizen",
            "RECEIPT_DOWNLOADED",
            "SUCCEEDED",
            {"tracking_ref": "LS-2026-TL001", "language": "mr", "internal_note": "drop-me"},
            t1,
        ),
    ]

    fake_conn.execute.side_effect = [g_cur, hist_cur, audit_cur]

    @contextmanager
    def _fake_tx(user_id: uuid.UUID, settings: Settings | None = None, role: str = "authenticated"):
        assert user_id == citizen.user_id
        yield fake_conn

    with patch("app.features.activity_timeline.service.open_rls_transaction", side_effect=_fake_tx):
        timeline = get_citizen_activity_timeline(
            citizen,
            "LS-2026-TL001",
            Settings(app_env="test"),
        )

    assert timeline.grievance_id == g_id
    assert timeline.current_status == "IN_PROGRESS"
    assert [item.reason_code for item in timeline.items] == [
        "CITIZEN_SUBMITTED",
        "RECEIPT_DOWNLOADED",
        "OFFICER_STARTED",
    ]
    receipt_item = timeline.items[1]
    assert receipt_item.source == "audit_event"
    assert receipt_item.safe_details == {"tracking_ref": "LS-2026-TL001", "language": "mr"}
    assert "Secret officer investigation note" not in timeline.model_dump_json()


def test_timeline_api_route_returns_expected_payload() -> None:
    """Authenticated GET /api/v1/grievances/{ref}/timeline returns timeline DTO."""
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="c@example.com")
    g_id = uuid.uuid4()
    now = datetime(2026, 11, 30, 8, 30, 0, tzinfo=UTC)

    app = create_app(Settings(app_env="test"))
    app.dependency_overrides[get_current_citizen] = lambda: citizen
    client = TestClient(app)

    expected = CitizenActivityTimelineResponse(
        grievance_id=g_id,
        tracking_ref="LS-2026-TL002",
        current_status="SUBMITTED",
        current_status_label="Submitted",
        items=[
            CitizenActivityEventItem(
                id="status:1",
                source="status_history",
                occurred_at=now,
                event_type="STATUS_TRANSITION",
                status_code="SUBMITTED",
                status_label="Submitted",
                actor_role="citizen",
                reason_code="CITIZEN_SUBMITTED",
                safe_note="Grievance submitted via LokSuno citizen portal.",
                safe_details={},
            )
        ],
    )

    with patch(
        "app.features.activity_timeline.service.get_citizen_activity_timeline",
        return_value=expected,
    ):
        res = client.get("/api/v1/grievances/LS-2026-TL002/timeline")
        assert res.status_code == 200
        body = res.json()
        assert body["tracking_ref"] == "LS-2026-TL002"
        assert len(body["items"]) == 1
