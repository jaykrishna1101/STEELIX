"""Tests for LokSuno C9 resolution feedback, dispute workflow, and O3 boundary."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app
from app.schemas.feedback_dispute import (
    O3IntegrationStatus,
    SubmitDisputeRequest,
)
from app.services import feedback_dispute_service
from app.services.feedback_dispute_service import TransitionHookResult


@dataclass
class _StoredFeedback:
    id: uuid.UUID
    grievance_id: uuid.UUID
    citizen_user_id: uuid.UUID
    grievance_status_at_submission: str
    rating: int
    resolution_confirmed: bool
    feedback_comment: str
    created_at: datetime


@dataclass
class _StoredDispute:
    id: uuid.UUID
    grievance_id: uuid.UUID
    citizen_user_id: uuid.UUID
    dispute_reason: str
    supporting_explanation: str | None
    grievance_status_at_dispute: str
    review_status: str
    related_status_history_id: uuid.UUID | None
    review_decision_note: str | None
    reviewed_at: datetime | None
    created_at: datetime


class _InMemoryC9Store:
    """In-memory RLS-aware store mirroring C9 feedback and dispute constraints."""

    def __init__(self) -> None:
        self.citizen_a_id = uuid.UUID("00000000-0000-4000-8000-000000000101")
        self.citizen_b_id = uuid.UUID("00000000-0000-4000-8000-000000000102")

        self.resolved_gid = uuid.UUID("00000000-0000-4000-8000-000000009101")
        self.resolved_ref = "LS-2026-RES0001"
        self.closed_gid = uuid.UUID("00000000-0000-4000-8000-000000009102")
        self.closed_ref = "LS-2026-CLS0002"
        self.in_progress_gid = uuid.UUID("00000000-0000-4000-8000-000000009103")
        self.in_progress_ref = "LS-2026-PRG0003"
        self.pending_review_gid = uuid.UUID("00000000-0000-4000-8000-000000009104")
        self.pending_review_ref = "LS-2026-REV0004"

        self.grievances: dict[uuid.UUID, dict[str, object]] = {
            self.resolved_gid: {
                "id": self.resolved_gid,
                "tracking_ref": self.resolved_ref,
                "citizen_user_id": self.citizen_a_id,
                "status": "RESOLVED",
            },
            self.closed_gid: {
                "id": self.closed_gid,
                "tracking_ref": self.closed_ref,
                "citizen_user_id": self.citizen_a_id,
                "status": "CLOSED",
            },
            self.in_progress_gid: {
                "id": self.in_progress_gid,
                "tracking_ref": self.in_progress_ref,
                "citizen_user_id": self.citizen_a_id,
                "status": "IN_PROGRESS",
            },
            self.pending_review_gid: {
                "id": self.pending_review_gid,
                "tracking_ref": self.pending_review_ref,
                "citizen_user_id": self.citizen_a_id,
                "status": "RESOLUTION_PENDING_REVIEW",
            },
        }
        self.feedbacks: list[_StoredFeedback] = []
        self.disputes: list[_StoredDispute] = []

    def rls_context(self, _user_id: uuid.UUID, _settings: Settings | None = None):
        store = self

        class _FakeResult:
            def __init__(self, rows: list[tuple[object, ...]]) -> None:
                self._rows = rows

            def fetchone(self):
                return self._rows[0] if self._rows else None

            def fetchall(self):
                return list(self._rows)

        class _FakeConn:
            def execute(self, sql: str, params: tuple[object, ...] = ()) -> _FakeResult:
                normalized = " ".join(sql.split())

                if "FROM app.grievances g WHERE" in normalized:
                    lookup_val, actor = params
                    for g in store.grievances.values():
                        if (g["id"] == lookup_val or g["tracking_ref"] == lookup_val) and g[
                            "citizen_user_id"
                        ] == actor:
                            return _FakeResult([(g["id"], g["tracking_ref"], g["status"])])
                    return _FakeResult([])

                if (
                    "SELECT id FROM app.grievance_resolution_feedback WHERE grievance_id = %s"
                    in normalized
                ):
                    gid = params[0]
                    matches = [(fb.id,) for fb in store.feedbacks if fb.grievance_id == gid]
                    return _FakeResult(matches)

                if "FROM app.grievance_resolution_feedback WHERE grievance_id = %s" in normalized:
                    gid = params[0]
                    matches = [
                        (
                            fb.id,
                            fb.grievance_id,
                            fb.grievance_status_at_submission,
                            fb.rating,
                            fb.resolution_confirmed,
                            fb.feedback_comment,
                            fb.created_at,
                        )
                        for fb in store.feedbacks
                        if fb.grievance_id == gid
                    ]
                    return _FakeResult(matches)

                if "INSERT INTO app.grievance_resolution_feedback" in normalized:
                    gid, cid, status_snap, rating_val, confirmed_val, comment_val = params
                    fb = _StoredFeedback(
                        id=uuid.uuid4(),
                        grievance_id=gid,  # type: ignore[arg-type]
                        citizen_user_id=cid,  # type: ignore[arg-type]
                        grievance_status_at_submission=str(status_snap),
                        rating=int(rating_val),  # type: ignore[arg-type]
                        resolution_confirmed=bool(confirmed_val),
                        feedback_comment=str(comment_val),
                        created_at=datetime.now(UTC),
                    )
                    store.feedbacks.append(fb)
                    return _FakeResult(
                        [
                            (
                                fb.id,
                                fb.grievance_id,
                                fb.grievance_status_at_submission,
                                fb.rating,
                                fb.resolution_confirmed,
                                fb.feedback_comment,
                                fb.created_at,
                            )
                        ]
                    )

                if (
                    "SELECT id FROM app.grievance_disputes WHERE grievance_id = %s "
                    "AND review_status IN" in normalized
                ):
                    gid = params[0]
                    active = [
                        (d.id,)
                        for d in store.disputes
                        if d.grievance_id == gid and d.review_status in ("PENDING", "UNDER_REVIEW")
                    ]
                    return _FakeResult(active)

                if "FROM app.grievance_disputes WHERE grievance_id = %s ORDER BY" in normalized:
                    gid = params[0]
                    rows = sorted(
                        [d for d in store.disputes if d.grievance_id == gid],
                        key=lambda d: (d.created_at, str(d.id)),
                        reverse=True,
                    )
                    return _FakeResult(
                        [
                            (
                                d.id,
                                d.grievance_id,
                                d.dispute_reason,
                                d.supporting_explanation,
                                d.grievance_status_at_dispute,
                                d.review_status,
                                d.related_status_history_id,
                                d.review_decision_note,
                                d.reviewed_at,
                                d.created_at,
                            )
                            for d in rows
                        ]
                    )

                if "INSERT INTO app.grievance_disputes" in normalized:
                    gid, cid, status_snap, reason_val, expl_val = params
                    dispute = _StoredDispute(
                        id=uuid.uuid4(),
                        grievance_id=gid,  # type: ignore[arg-type]
                        citizen_user_id=cid,  # type: ignore[arg-type]
                        dispute_reason=str(reason_val),
                        supporting_explanation=str(expl_val) if expl_val is not None else None,
                        grievance_status_at_dispute=str(status_snap),
                        review_status="PENDING",
                        related_status_history_id=None,
                        review_decision_note=None,
                        reviewed_at=None,
                        created_at=datetime.now(UTC),
                    )
                    store.disputes.append(dispute)
                    return _FakeResult(
                        [
                            (
                                dispute.id,
                                dispute.grievance_id,
                                dispute.dispute_reason,
                                dispute.supporting_explanation,
                                dispute.grievance_status_at_dispute,
                                dispute.review_status,
                                dispute.related_status_history_id,
                                dispute.review_decision_note,
                                dispute.reviewed_at,
                                dispute.created_at,
                            )
                        ]
                    )

                if (
                    "UPDATE app.grievance_disputes SET review_status = 'ACCEPTED_REOPENED'"
                    in normalized
                ):
                    hist_id, dispute_id = params
                    for d in store.disputes:
                        if d.id == dispute_id:
                            d.review_status = "ACCEPTED_REOPENED"
                            d.related_status_history_id = hist_id  # type: ignore[assignment]
                            d.reviewed_at = datetime.now(UTC)
                            return _FakeResult(
                                [
                                    (
                                        d.id,
                                        d.grievance_id,
                                        d.dispute_reason,
                                        d.supporting_explanation,
                                        d.grievance_status_at_dispute,
                                        d.review_status,
                                        d.related_status_history_id,
                                        d.review_decision_note,
                                        d.reviewed_at,
                                        d.created_at,
                                    )
                                ]
                            )
                    return _FakeResult([])

                raise AssertionError(f"Unhandled SQL query in C9 test store: {normalized}")

        @contextmanager
        def _txn():
            yield _FakeConn()

        return _txn()


def _make_client_for_actor(actor_holder: dict[str, AuthenticatedCitizen]) -> TestClient:
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_project_ref="example",
        )
    )
    app.dependency_overrides[get_current_citizen] = lambda: actor_holder["current"]
    return TestClient(app)


def test_c9_routes_require_authentication_401() -> None:
    """Every C9 feedback and dispute route must reject unauthenticated callers with 401."""
    app = create_app(
        Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_project_ref="example",
        )
    )
    client = TestClient(app)
    for method, path in [
        ("GET", "/api/v1/grievances/LS-2026-RES0001/resolution-feedback"),
        ("POST", "/api/v1/grievances/LS-2026-RES0001/resolution-feedback"),
        ("POST", "/api/v1/grievances/LS-2026-RES0001/disputes"),
    ]:
        res = client.request(method, path)
        assert res.status_code == 401, f"{method} {path} returned {res.status_code}"


def test_c9_feedback_eligibility_validation_duplicate_and_isolation() -> None:
    """Test eligible vs ineligible feedback, validation, duplicate rejection, and ownership."""
    store = _InMemoryC9Store()
    actor_holder = {
        "current": AuthenticatedCitizen(user_id=store.citizen_a_id, email="citizen.a@example.org")
    }
    client = _make_client_for_actor(actor_holder)

    with patch.object(
        feedback_dispute_service, "open_rls_transaction", side_effect=store.rls_context
    ):
        # 1. Ineligible statuses (IN_PROGRESS and RESOLUTION_PENDING_REVIEW) -> eligible false + 409
        for inel_ref in [store.in_progress_ref, store.pending_review_ref]:
            ov = client.get(f"/api/v1/grievances/{inel_ref}/resolution-feedback")
            assert ov.status_code == 200
            assert ov.json()["eligible_for_feedback"] is False
            assert ov.json()["eligible_for_dispute"] is False

            r_inel = client.post(
                f"/api/v1/grievances/{inel_ref}/resolution-feedback",
                json={
                    "rating": 5,
                    "resolution_confirmed": True,
                    "feedback_comment": "Premature feedback",
                },
            )
            assert r_inel.status_code == 409

        # 2. Invalid ratings, empty/whitespace comments, and direct status injection -> 422
        for bad_fb in [
            {"rating": 0, "resolution_confirmed": True, "feedback_comment": "Valid comment"},
            {"rating": 6, "resolution_confirmed": True, "feedback_comment": "Valid comment"},
            {"rating": 4, "resolution_confirmed": True, "feedback_comment": ""},
            {"rating": 4, "resolution_confirmed": True, "feedback_comment": "   \n  "},
            {
                "rating": 2,
                "resolution_confirmed": False,
                "feedback_comment": "Not fixed",
                "status": "REOPENED",
            },
        ]:
            r_bad = client.post(
                f"/api/v1/grievances/{store.resolved_ref}/resolution-feedback",
                json=bad_fb,
            )
            assert r_bad.status_code == 422

        # 3. Cross-citizen B denied cleanly (404)
        actor_holder["current"] = AuthenticatedCitizen(
            user_id=store.citizen_b_id, email="citizen.b@example.org"
        )
        assert (
            client.get(f"/api/v1/grievances/{store.resolved_ref}/resolution-feedback").status_code
            == 404
        )
        assert (
            client.post(
                f"/api/v1/grievances/{store.resolved_ref}/resolution-feedback",
                json={
                    "rating": 1,
                    "resolution_confirmed": False,
                    "feedback_comment": "Cross-citizen hijack attempt",
                },
            ).status_code
            == 404
        )

        # 4. Citizen A submits valid feedback on RESOLVED grievance -> 201
        actor_holder["current"] = AuthenticatedCitizen(
            user_id=store.citizen_a_id, email="citizen.a@example.org"
        )
        r_ok = client.post(
            f"/api/v1/grievances/{store.resolved_ref}/resolution-feedback",
            json={
                "rating": 5,
                "resolution_confirmed": True,
                "feedback_comment": "Pipeline repair was completed promptly.",
            },
        )
        assert r_ok.status_code == 201
        fb_json = r_ok.json()
        assert fb_json["rating"] == 5
        assert fb_json["resolution_confirmed"] is True
        assert fb_json["grievance_status_at_submission"] == "RESOLVED"

        # 5. Duplicate feedback blocked (409), prior feedback intact
        r_dup = client.post(
            f"/api/v1/grievances/{store.resolved_ref}/resolution-feedback",
            json={
                "rating": 1,
                "resolution_confirmed": False,
                "feedback_comment": "Attempt to overwrite previous feedback",
            },
        )
        assert r_dup.status_code == 409

        ov_after = client.get(f"/api/v1/grievances/{store.resolved_ref}/resolution-feedback").json()
        assert ov_after["eligible_for_feedback"] is False
        assert ov_after["feedback"]["feedback_comment"] == "Pipeline repair was completed promptly."

        # 6. CLOSED status is also eligible for feedback
        r_closed_ok = client.post(
            f"/api/v1/grievances/{store.closed_ref}/resolution-feedback",
            json={
                "rating": 3,
                "resolution_confirmed": False,
                "feedback_comment": "Closed without testing water flow.",
            },
        )
        assert r_closed_ok.status_code == 201
        assert r_closed_ok.json()["grievance_status_at_submission"] == "CLOSED"


def test_c9_dispute_submission_pending_review_and_no_direct_status_change() -> None:
    """Dispute logs a PENDING review request without modifying grievance status directly."""
    store = _InMemoryC9Store()
    actor_holder = {
        "current": AuthenticatedCitizen(user_id=store.citizen_a_id, email="citizen.a@example.org")
    }
    client = _make_client_for_actor(actor_holder)

    with patch.object(
        feedback_dispute_service, "open_rls_transaction", side_effect=store.rls_context
    ):
        # Ineligible grievance cannot be disputed (409)
        assert (
            client.post(
                f"/api/v1/grievances/{store.in_progress_ref}/disputes",
                json={"dispute_reason": "Still ongoing"},
            ).status_code
            == 409
        )

        # Attempt to inject review_status / canonical_status rejected (422)
        assert (
            client.post(
                f"/api/v1/grievances/{store.resolved_ref}/disputes",
                json={
                    "dispute_reason": "Pipe still leaks",
                    "review_status": "ACCEPTED_REOPENED",
                },
            ).status_code
            == 422
        )

        # Cross-citizen B cannot dispute Citizen A's grievance
        actor_holder["current"] = AuthenticatedCitizen(
            user_id=store.citizen_b_id, email="citizen.b@example.org"
        )
        assert (
            client.post(
                f"/api/v1/grievances/{store.resolved_ref}/disputes",
                json={"dispute_reason": "Unauthorized dispute"},
            ).status_code
            == 404
        )

        # Citizen A submits valid dispute -> PENDING, grievance status remains RESOLVED
        actor_holder["current"] = AuthenticatedCitizen(
            user_id=store.citizen_a_id, email="citizen.a@example.org"
        )
        r_dispute = client.post(
            f"/api/v1/grievances/{store.resolved_ref}/disputes",
            json={
                "dispute_reason": "Leak restarted after two hours",
                "supporting_explanation": "Water pooling near electric pole again.",
            },
        )
        assert r_dispute.status_code == 201
        d_json = r_dispute.json()
        assert d_json["review_status"] == "PENDING"
        assert d_json["o3_transition_applied"] is False
        assert d_json["related_status_history_id"] is None
        assert store.grievances[store.resolved_gid]["status"] == "RESOLVED"

        # Second open dispute rejected cleanly (409)
        assert (
            client.post(
                f"/api/v1/grievances/{store.resolved_ref}/disputes",
                json={"dispute_reason": "Duplicate dispute attempt"},
            ).status_code
            == 409
        )

        overview = client.get(f"/api/v1/grievances/{store.resolved_ref}/resolution-feedback").json()
        assert overview["canonical_status"] == "RESOLVED"
        assert overview["has_active_dispute"] is True
        assert overview["eligible_for_dispute"] is False
        assert overview["o3_integration_status"] == "PENDING_O3_ENGINE"
        assert len(overview["disputes"]) == 1


def test_c9_mocked_o3_canonical_transition_contract() -> None:
    """Verify typed CanonicalTransitionPort links status-history ID when O3 is connected."""
    store = _InMemoryC9Store()
    citizen = AuthenticatedCitizen(user_id=store.citizen_a_id, email="citizen.a@example.org")
    reopen_history_id = uuid.uuid4()

    class _MockConnectedO3Adapter:
        integration_status: O3IntegrationStatus = "CONNECTED"

        def request_reopen_from_dispute(
            self,
            conn,
            *,
            grievance_id: uuid.UUID,
            dispute_id: uuid.UUID,
            actor_user_id: uuid.UUID,
            dispute_reason: str,
        ) -> TransitionHookResult:
            store.grievances[grievance_id]["status"] = "REOPENED"
            return TransitionHookResult(
                integration_status="CONNECTED",
                transition_applied=True,
                related_status_history_id=reopen_history_id,
            )

    with patch.object(
        feedback_dispute_service, "open_rls_transaction", side_effect=store.rls_context
    ):
        dispute = feedback_dispute_service.submit_resolution_dispute(
            citizen,
            store.resolved_ref,
            SubmitDisputeRequest(dispute_reason="Valve still broken"),
            transition_port=_MockConnectedO3Adapter(),
        )
        overview = feedback_dispute_service.get_resolution_feedback_overview(
            citizen,
            store.resolved_ref,
            transition_port=_MockConnectedO3Adapter(),
        )

    assert dispute.review_status == "ACCEPTED_REOPENED"
    assert dispute.o3_transition_applied is True
    assert dispute.related_status_history_id == reopen_history_id
    assert overview.o3_integration_status == "CONNECTED"
    assert overview.canonical_status == "REOPENED"


def test_c9_migration_sql_rls_triggers_and_grants() -> None:
    """Verify C9 SQL migration enforces triggers, constraints, grants, and RLS policies."""
    sql_path = (
        Path(__file__).resolve().parents[2]
        / "supabase"
        / "migrations"
        / "20261129000300_c9_resolution_feedback_dispute.sql"
    )
    sql = sql_path.read_text(encoding="utf-8")

    for required in [
        "CREATE TABLE IF NOT EXISTS app.grievance_resolution_feedback",
        "CREATE TABLE IF NOT EXISTS app.grievance_disputes",
        "CONSTRAINT uq_grievance_feedback_per_grievance UNIQUE (grievance_id)",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_grievance_dispute_active",
        "CREATE TRIGGER trg_validate_c9_feedback_eligibility",
        "CREATE TRIGGER trg_validate_c9_dispute_submission",
        "CREATE TRIGGER trg_c9_dispute_immutable",
        "REVOKE ALL ON TABLE app.grievance_resolution_feedback FROM PUBLIC, anon, authenticated",
        "REVOKE ALL ON TABLE app.grievance_disputes FROM PUBLIC, anon, authenticated",
        "GRANT SELECT, INSERT ON TABLE app.grievance_resolution_feedback TO authenticated",
        "CREATE POLICY grievance_feedback_citizen_insert ON app.grievance_resolution_feedback",
        "CREATE POLICY grievance_disputes_citizen_insert ON app.grievance_disputes",
        "CREATE POLICY grievance_disputes_staff_review_update ON app.grievance_disputes",
    ]:
        assert required in sql, f"Missing C9 SQL guard: {required}"
