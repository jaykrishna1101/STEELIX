"""Tests for LokSuno P2 Before/After Audit Comparison API, allowlist, RLS, and P1 adapter."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app
from app.services import officer_audit_service
from app.services.officer_audit_service import AuditComparisonQuery
from tests.test_o7_officer_queue import _InMemoryO7Store


class _FakeAuditCursor:
    def __init__(self, rows: list[tuple[object, ...]]) -> None:
        self._rows = rows

    def fetchone(self) -> tuple[object, ...] | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[tuple[object, ...]]:
        return list(self._rows)


class _InMemoryP2Store(_InMemoryO7Store):
    """RLS-scoped store supporting P2 grievance lookup under officer/supervisor scope."""

    def __init__(self) -> None:
        super().__init__()
        now = datetime.now(UTC)
        self.g_water_id = uuid.UUID("00000000-0000-4000-8000-00000000f001")
        self.g_sensitive_id = uuid.UUID("00000000-0000-4000-8000-00000000f002")
        self.g_roads_id = uuid.UUID("00000000-0000-4000-8000-00000000f003")
        self.grievances = [
            {
                "id": self.g_water_id,
                "tracking_ref": "LS-AUD-001",
                "title": "Water leak",
                "public_summary": "Summary",
                "category_id": "C003",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "status": "IN_PROGRESS",
                "priority": "HIGH",
                "assigned_officer_id": self.officer_water_nanded,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": self.g_sensitive_id,
                "tracking_ref": "LS-AUD-SENS-002",
                "title": "Sensitive water case",
                "public_summary": "Sensitive summary",
                "category_id": "C004",
                "department_id": self.dept_water,
                "jurisdiction_id": self.jur_nanded,
                "status": "ASSIGNED",
                "priority": "CRITICAL",
                "assigned_officer_id": self.officer_water_kinwat,
                "is_sensitive": True,
                "citizen_user_id": self.citizen_id,
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": self.g_roads_id,
                "tracking_ref": "LS-AUD-ROADS-003",
                "title": "Roads pothole",
                "public_summary": "Summary",
                "category_id": "C001",
                "department_id": self.dept_roads,
                "jurisdiction_id": self.jur_nanded,
                "status": "SUBMITTED",
                "priority": "MEDIUM",
                "assigned_officer_id": None,
                "is_sensitive": False,
                "citizen_user_id": self.citizen_id,
                "created_at": now,
                "updated_at": now,
            },
        ]

    @contextmanager
    def rls_context(self, user_id: uuid.UUID, settings=None):
        store = self
        store.current_actor_id = user_id
        with super().rls_context(user_id, settings) as base_conn:

            class _P2Conn:
                def execute(self, sql: str, params: tuple[object, ...] = ()):
                    norm = " ".join(sql.split())
                    if "SELECT g.id, g.tracking_ref, g.is_sensitive FROM app.grievances g" in norm:
                        target = params[-1]
                        matched = [
                            (g["id"], g["tracking_ref"], g["is_sensitive"])
                            for g in store.grievances
                            if store._visible_to_actor(g, user_id)
                            and (g["id"] == target or g["tracking_ref"] == target)
                        ]
                        return _FakeAuditCursor(matched[:1])
                    return base_conn.execute(sql, params)

            yield _P2Conn()


class _MockP1AuditProvider:
    """Test adapter implementing P1AuditEventProvider."""

    def __init__(self, events: list[object]) -> None:
        self._events = events

    @property
    def is_available(self) -> bool:
        return True

    def list_grievance_events(self, conn: object, grievance_id: uuid.UUID) -> list[object]:
        return list(self._events)


def _build_client(actor_id: uuid.UUID) -> TestClient:
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_anon_key="anon-key",
            supabase_jwt_secret="test-secret",
            database_url="postgresql://postgres:postgres@localhost:5432/postgres",
        )
    )
    app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
        user_id=actor_id,
        email="staff@loksuno.in",
    )
    return TestClient(app)


def test_p2_unavailable_provider_and_authorization() -> None:
    assert officer_audit_service._DEFAULT_PROVIDER.is_available is True
    store = _InMemoryP2Store()

    with (
        patch.object(officer_audit_service, "open_rls_transaction", side_effect=store.rls_context),
        patch.object(
            officer_audit_service,
            "_DEFAULT_PROVIDER",
            officer_audit_service.UnavailableP1AuditProvider(),
        ),
    ):
        # Citizen denied -> 403
        citizen_client = _build_client(store.citizen_id)
        assert (
            citizen_client.get("/api/v1/officer/grievances/LS-AUD-001/audit-comparison").status_code
            == 403
        )

        # Cross-department grievance -> 404 (fail closed, no leakage)
        officer_client = _build_client(store.officer_water_nanded)
        assert (
            officer_client.get(
                "/api/v1/officer/grievances/LS-AUD-ROADS-003/audit-comparison"
            ).status_code
            == 404
        )

        # Sensitive grievance assigned to another officer -> 404
        assert (
            officer_client.get(
                "/api/v1/officer/grievances/LS-AUD-SENS-002/audit-comparison"
            ).status_code
            == 404
        )

        # Authorized grievance with default UnavailableP1AuditProvider -> explicit unavailable state
        res = officer_client.get("/api/v1/officer/grievances/LS-AUD-001/audit-comparison")
        assert res.status_code == 200
        body = res.json()
        assert body["provider_status"] == "unavailable"
        assert body["events"] == []
        assert body["is_empty"] is True
        assert "P1" in body["unavailable_reason"]


def test_p2_mocked_p1_provider_diff_allowlist_escaping_and_pagination() -> None:
    store = _InMemoryP2Store()
    events = [
        # Event 1 (older): multiple fields, unchanged field, disallowed fields & XSS
        {
            "event_id": "evt-001",
            "grievance_id": str(store.g_water_id),
            "event_type": "MODERATION_CORRECTION",
            "actor_id": str(store.supervisor_water),
            "actor_type": "supervisor",
            "occurred_at": "2026-11-10T09:00:00Z",
            "changed_fields": [
                "priority",
                "category_id",
                "status",
                "public_summary",
                "raw_complaint_text",
                "citizen_user_id",
                "password",
            ],
            "previous_values": {
                "priority": "MEDIUM",
                "category_id": "C001",
                "status": "SUBMITTED",
                "public_summary": "Old summary",
                "raw_complaint_text": "SECRET RAW",
                "citizen_user_id": "cit-123",
                "password": "secret",
            },
            "new_values": {
                "priority": "HIGH",
                "category_id": "C003",
                "status": "SUBMITTED",  # unchanged -> MUST be excluded
                "public_summary": "<script>alert(1)</script>",
                "raw_complaint_text": "NEW SECRET RAW",
                "citizen_user_id": "cit-456",
                "password": "newsecret",
            },
            "change_reason": "Corrected triage <priority> & category",
            "source": "p1_audit_stream",
        },
        # Event 2 (newer): status transition
        {
            "event_id": "evt-002",
            "grievance_id": str(store.g_water_id),
            "event_type": "STATUS_TRANSITION",
            "actor_id": str(store.officer_water_nanded),
            "actor_type": "officer",
            "occurred_at": "2026-11-12T10:00:00Z",
            "changed_fields": ["status"],
            "previous_values": {"status": "SUBMITTED"},
            "new_values": {"status": "IN_PROGRESS"},
            "change_reason": "Field inspection started",
            "source": "p1_audit_stream",
        },
        # Malformed event -> safely counted and skipped
        {"event_id": "", "grievance_id": "not-a-uuid"},
    ]
    provider = _MockP1AuditProvider(events)
    actor = AuthenticatedCitizen(user_id=store.officer_water_nanded, email="off@loksuno.in")

    with patch.object(officer_audit_service, "open_rls_transaction", side_effect=store.rls_context):
        res = officer_audit_service.get_grievance_audit_comparison(
            actor,
            "LS-AUD-001",
            AuditComparisonQuery(limit=1, offset=0),
            provider=provider,
        )
        assert res.provider_status == "available"
        assert res.malformed_event_count == 1
        assert res.pagination.total == 2
        assert res.pagination.has_more is True
        # Chronological newest first -> evt-002 first
        assert res.events[0].event_id == "evt-002"
        assert res.events[0].actor_label == "You (Staff)"

        # Page 2 -> evt-001
        res_p2 = officer_audit_service.get_grievance_audit_comparison(
            actor,
            "LS-AUD-001",
            AuditComparisonQuery(limit=1, offset=1),
            provider=provider,
        )
        ev1 = res_p2.events[0]
        assert ev1.event_id == "evt-001"
        assert set(ev1.changed_fields) == {"priority", "category_id", "public_summary"}
        assert "raw_complaint_text" not in ev1.changed_fields
        assert "citizen_user_id" not in ev1.changed_fields
        assert "password" not in ev1.changed_fields
        assert "status" not in ev1.changed_fields  # unchanged excluded

        summary_diff = next(d for d in ev1.field_diffs if d.field_name == "public_summary")
        assert summary_diff.after_value == "&lt;script&gt;alert(1)&lt;/script&gt;"
        assert ev1.change_reason == "Corrected triage &lt;priority&gt; &amp; category"

        # Sensitive case excludes public_summary even when in allowlist
        sens_provider = _MockP1AuditProvider(
            [
                {
                    "event_id": "evt-sens-1",
                    "grievance_id": str(store.g_sensitive_id),
                    "event_type": "MODERATION_CORRECTION",
                    "actor_id": str(store.officer_water_kinwat),
                    "actor_type": "officer",
                    "occurred_at": "2026-11-12T10:00:00Z",
                    "changed_fields": ["priority", "public_summary"],
                    "previous_values": {"priority": "HIGH", "public_summary": "A"},
                    "new_values": {"priority": "CRITICAL", "public_summary": "B"},
                }
            ]
        )
        kinwat_actor = AuthenticatedCitizen(
            user_id=store.officer_water_kinwat, email="kinwat@loksuno.in"
        )
        sens_res = officer_audit_service.get_grievance_audit_comparison(
            kinwat_actor,
            "LS-AUD-SENS-002",
            AuditComparisonQuery(),
            provider=sens_provider,
        )
        assert sens_res.events[0].changed_fields == ["priority"]

        # Filters: event_type + date_from
        filtered = officer_audit_service.get_grievance_audit_comparison(
            actor,
            "LS-AUD-001",
            AuditComparisonQuery(
                event_type="MODERATION_CORRECTION",
                date_from=datetime(2026, 11, 1, tzinfo=UTC).date(),
                date_to=datetime(2026, 11, 11, tzinfo=UTC).date(),
            ),
            provider=provider,
        )
        assert [e.event_id for e in filtered.events] == ["evt-001"]

        # Empty history when provider has no events for grievance
        empty_res = officer_audit_service.get_grievance_audit_comparison(
            actor,
            "LS-AUD-001",
            AuditComparisonQuery(),
            provider=_MockP1AuditProvider([]),
        )
        assert empty_res.provider_status == "available"
        assert empty_res.is_empty is True
