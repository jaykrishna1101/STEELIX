"""Targeted regression tests covering validated LokSuno U/O/A handoff fixes."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import psycopg
import pytest
from fastapi import HTTPException

from app.core.auth import AuthenticatedCitizen, _verify_via_auth_server
from app.core.config import Settings
from app.features.ai_case.contracts import (
    CaseGrievanceDraftDTO,
    DraftLocationConfirmation,
    ExplicitSubmissionConfirmation,
)
from app.features.ai_case.drafting_service import (
    _DRAFT_STORE,
    _DRAFT_STORE_LOCK,
    submit_draft_with_explicit_confirmation,
)
from app.features.ai_case.resolution_service import (
    ResolutionVerifyRequest,
    _handle_verify_resolution,
)
from app.features.department_ai.embedding_client import EmbeddingVector
from app.features.department_ai.knowledge_and_incident_schemas import (
    DepartmentKnowledgeSourceRecord,
    KnowledgeChunkRecord,
)
from app.features.department_ai.knowledge_service import DepartmentKnowledgeService
from app.features.department_ai.model_client import ModelToolCall, ModelTurnResponse
from app.features.department_ai.phase4_schemas import (
    DepartmentWorkExecutionRecord,
    DepartmentWorkItemRecord,
)
from app.features.department_ai.schemas import ToolGrantInput
from app.features.department_ai.validators import validate_tool_grants
from app.features.department_ai.work_execution_service import DepartmentWorkExecutionService
from app.features.event_replay.service import (
    get_operational_timeline,
    reconstruct_historical_state,
)
from app.features.retention_policies.schemas import RetentionSimulationRequest
from app.features.retention_policies.service import simulate_retention_run
from app.features.status_transitions.schemas import TransitionRequest
from app.features.status_transitions.service import (
    apply_status_transition_in_tx,
    get_allowed_transitions,
)
from app.features.supervisor_review.schemas import SupervisorDisputeDecisionRequest
from app.features.supervisor_review.service import (
    apply_supervisor_dispute_decision,
    list_supervisor_disputes,
)
from app.schemas.admin import AdminInviteOfficerRequest
from app.schemas.citizen import CreateGrievanceRequest
from app.services import admin_service, report_export_service
from app.services.grievance_intake_service import create_manual_grievance_idempotent
from app.services.public_rate_limiter import PostgresSharedRateLimiter


class _FakeResult:
    def __init__(self, row=None, rows=None):
        self._row = row
        self._rows = list(rows) if rows is not None else ([] if row is None else [row])

    def fetchone(self):
        return self._row

    def fetchall(self):
        return list(self._rows)


# ---------------------------------------------------------------------------
# U01-U03: Resolution Verification Honesty, Missing Notes & Cross-Script Parity
# ---------------------------------------------------------------------------


def test_u01_u03_resolution_verification_confidence_and_cross_script_parity() -> None:
    gid = str(uuid.uuid4())
    missing_notes = _handle_verify_resolution(
        ResolutionVerifyRequest(
            grievance_id=gid,
            original_title="Broken drinking water valve in Vazirabad",
            original_description="Water pipe leaking continuously near Vazirabad junction.",
            officer_resolution_notes="",
            resolution_evidence_attached=False,
        ),
        MagicMock(),
        MagicMock(),
    )
    assert missing_notes.recommends_reopen_or_dispute is True
    assert missing_notes.confidence <= 0.35
    assert any("missing" in item.lower() for item in missing_notes.unresolved_points)

    cross_script = _handle_verify_resolution(
        ResolutionVerifyRequest(
            grievance_id=gid,
            original_title="Broken drinking water valve in Vazirabad",
            original_description="Water pipe leaking continuously near Vazirabad junction.",
            officer_resolution_notes="दुरुस्ती पूर्ण झाली असून नवीन झडप बसवली आहे.",
            resolution_evidence_attached=True,
        ),
        MagicMock(),
        MagicMock(),
    )
    assert cross_script.confidence <= 0.35
    assert any("cross-language" in item.lower() for item in cross_script.unresolved_points)
    assert "not visual ai media inspection" in cross_script.citizen_explanation.lower()

    matched = _handle_verify_resolution(
        ResolutionVerifyRequest(
            grievance_id=gid,
            original_title="Water valve leakage",
            original_description="Broken water valve near Vazirabad market.",
            officer_resolution_notes=(
                "Replaced leaking water valve near Vazirabad market and restored supply."
            ),
            resolution_evidence_attached=True,
        ),
        MagicMock(),
        MagicMock(),
    )
    assert matched.recommends_reopen_or_dispute is False
    assert matched.confidence == 0.65


# ---------------------------------------------------------------------------
# U05: Supervisor Dispute Review Queue & Atomic ACCEPT_REOPEN / REJECT
# ---------------------------------------------------------------------------


def test_u05_supervisor_dispute_queue_and_atomic_decision() -> None:
    actor = AuthenticatedCitizen(user_id=uuid.uuid4(), email="sup@loksuno.gov")
    dept_id = uuid.uuid4()
    other_dept_id = uuid.uuid4()
    gid = uuid.uuid4()
    dispute_id = uuid.uuid4()
    hist_id = uuid.uuid4()
    now = datetime.now(UTC)
    queries: list[str] = []

    class _DisputeCursor:
        def __init__(self, row=None, rows=None):
            self._row = row
            self._rows = rows or []

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql: str, params=None):
            queries.append(" ".join(sql.split()))
            if "FROM app.grievance_disputes gd" in sql and "COUNT" in sql:
                self._row = (1,)
                return self
            if "FROM app.grievance_disputes gd" in sql and "ORDER BY" in sql:
                self._rows = [
                    (
                        dispute_id,
                        gid,
                        "LS-2026-DISP1",
                        "Water valve leak",
                        "RESOLVED",
                        "RESOLVED",
                        "WORK_NOT_DONE",
                        "Valve still leaking today",
                        "PENDING",
                        dept_id,
                        "Water Supply",
                        "Nanded",
                        None,
                        None,
                        None,
                        now,
                    )
                ]
                return self
            if "FROM app.grievance_disputes gd" in sql and "FOR UPDATE" in sql:
                self._row = (
                    dispute_id,
                    gid,
                    "PENDING",
                    "WORK_NOT_DONE",
                    "LS-2026-DISP1",
                    "RESOLVED",
                    2,
                    dept_id,
                    now,
                    None,
                    False,
                    None,
                )
                return self
            if "FROM app.grievances g" in sql and "FOR UPDATE" in sql:
                self._row = (
                    gid,
                    "LS-2026-DISP1",
                    "RESOLVED",
                    2,
                    False,
                    now,
                    None,
                    dept_id,
                    None,
                    False,
                )
                return self
            if "FROM app.staff_assignments" in sql and "department_id = %s::uuid" not in sql:
                self._row = ("supervisor", dept_id, None)
                self._rows = [("supervisor", dept_id, None)]
                return self
            if "FROM app.staff_assignments" in sql and "department_id = %s::uuid" in sql:
                req_dept = params[1] if params and len(params) > 1 else None
                self._rows = [("supervisor",)] if req_dept == dept_id else []
                self._row = ("supervisor",) if req_dept == dept_id else None
                return self
            if "INSERT INTO app.grievance_status_history" in sql:
                self._row = (hist_id, now)
                return self
            if "UPDATE app.grievances" in sql:
                self._row = (3, now)
                return self
            if "UPDATE app.grievance_disputes" in sql:
                self._row = (now,)
                return self
            self._row = None
            self._rows = []
            return self

        def fetchone(self):
            return self._row

        def fetchall(self):
            return self._rows

    class _DisputeConn:
        def cursor(self):
            return _DisputeCursor()

        def execute(self, sql: str, params=None):
            return _DisputeCursor().execute(sql, params)

    @contextmanager
    def _fake_rls(_uid, settings=None):
        yield _DisputeConn()

    with (
        patch("app.features.supervisor_review.service.open_rls_transaction", _fake_rls),
        patch("app.features.supervisor_review.service.record_audit_event"),
        patch("app.features.status_transitions.service.record_audit_event"),
    ):
        listed = list_supervisor_disputes(actor, Settings())
        assert listed.total == 1
        assert listed.items[0].dispute_id == dispute_id

        decision = apply_supervisor_dispute_decision(
            actor,
            dispute_id,
            SupervisorDisputeDecisionRequest(
                decision="ACCEPT_REOPEN",
                decision_note="Verified leakage continues; reopening for field repair.",
                expected_version=2,
            ),
            Settings(),
        )
        assert decision.review_status == "ACCEPTED_REOPENED"
        assert decision.to_status == "REOPENED"
        assert decision.status_history_id == hist_id
        assert any("closed_at = %s" in q or "closed_at = NULL" in q for q in queries)

        # Cross-department dispute rejects supervisor with 403
        class _CrossDeptCursor(_DisputeCursor):
            def execute(self, sql: str, params=None):
                res = super().execute(sql, params)
                if "FROM app.grievance_disputes gd" in sql and "FOR UPDATE" in sql:
                    self._row = (
                        dispute_id,
                        gid,
                        "PENDING",
                        "WORK_NOT_DONE",
                        "LS-2026-DISP2",
                        "RESOLVED",
                        2,
                        other_dept_id,
                        now,
                    )
                return res

        class _CrossDeptConn:
            def cursor(self):
                return _CrossDeptCursor()

        @contextmanager
        def _fake_cross_rls(_uid, settings=None):
            yield _CrossDeptConn()

        with patch("app.features.supervisor_review.service.open_rls_transaction", _fake_cross_rls):
            with pytest.raises(HTTPException) as exc:
                apply_supervisor_dispute_decision(
                    actor,
                    dispute_id,
                    SupervisorDisputeDecisionRequest(
                        decision="REJECT",
                        decision_note="Attempting cross-dept rejection",
                    ),
                    Settings(),
                )
            assert exc.value.status_code == 403

        # Sensitive case dispute rejects non-admin unassigned supervisor (403)
        class _SensitiveCursor(_DisputeCursor):
            def execute(self, sql: str, params=None):
                res = super().execute(sql, params)
                if "FROM app.grievance_disputes gd" in sql and "FOR UPDATE" in sql:
                    self._row = (
                        dispute_id,
                        gid,
                        "PENDING",
                        "WORK_NOT_DONE",
                        "LS-2026-SENSDISP",
                        "CLOSED",
                        2,
                        dept_id,
                        now,
                        None,
                        True,
                        uuid.uuid4(),
                    )
                return res

        class _SensitiveConn:
            def cursor(self):
                return _SensitiveCursor()

        @contextmanager
        def _fake_sens_rls(_uid, settings=None):
            yield _SensitiveConn()

        with patch("app.features.supervisor_review.service.open_rls_transaction", _fake_sens_rls):
            with pytest.raises(HTTPException) as exc_sens:
                apply_supervisor_dispute_decision(
                    actor,
                    dispute_id,
                    SupervisorDisputeDecisionRequest(
                        decision="ACCEPT_REOPEN",
                        decision_note="Should require admin or assigned supervisor.",
                    ),
                    Settings(),
                )
            assert exc_sens.value.status_code == 403


# ---------------------------------------------------------------------------
# U08 & U09: Auth Upstream 503 vs 401 & Fail-Closed Postgres Rate Limiter
# ---------------------------------------------------------------------------


def test_u08_auth_server_distinguishes_transient_503_from_401() -> None:
    def _mock_resp(code: int):
        resp = MagicMock()
        resp.status_code = code
        return resp

    with patch("app.core.auth.httpx.get", return_value=_mock_resp(401)):
        with pytest.raises(HTTPException) as exc_401:
            _verify_via_auth_server("tok", "https://proj.supabase.co", "pub-key")
        assert exc_401.value.status_code == 401

    for transient_code in (429, 502, 503):
        with patch("app.core.auth.httpx.get", return_value=_mock_resp(transient_code)):
            with pytest.raises(HTTPException) as exc_503:
                _verify_via_auth_server("tok", "https://proj.supabase.co", "pub-key")
            assert exc_503.value.status_code == 503


def test_u09_postgres_rate_limiter_enforces_limit_and_fails_closed() -> None:
    limiter = PostgresSharedRateLimiter(Settings(), limit_per_minute=2, window_seconds=60)

    @contextmanager
    def _broken_db(_settings):
        raise psycopg.errors.UndefinedTable("missing public_rate_limit_windows")
        yield

    with patch("app.core.database.open_backend_service_transaction", _broken_db):
        with pytest.raises(HTTPException) as exc_503:
            limiter.check_and_consume("client-1", "/api/v1/public/grievances")
        assert exc_503.value.status_code == 503

    counts = iter([(1,), (3,)])

    class _RateConn:
        def execute(self, _sql, _params=None):
            return _FakeResult(row=next(counts))

    @contextmanager
    def _working_db(_settings):
        yield _RateConn()

    with patch("app.core.database.open_backend_service_transaction", _working_db):
        first = limiter.check_and_consume("client-1", "/api/v1/public/grievances")
        assert first.allowed is True
        assert first.remaining == 1

        with pytest.raises(HTTPException) as exc_429:
            limiter.check_and_consume("client-1", "/api/v1/public/grievances")
        assert exc_429.value.status_code == 429
        assert "Retry-After" in (exc_429.value.headers or {})


# ---------------------------------------------------------------------------
# U10: Intake Advisory Lock + Fail-Closed Idempotency Store & Draft Replay
# ---------------------------------------------------------------------------


def test_u10_manual_intake_fails_closed_on_missing_idempotency_table_and_draft_replays() -> None:
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="cit@loksuno.gov")
    payload = CreateGrievanceRequest(
        category_id="CAT-WATER-01",
        subcategory="Low Water Pressure",
        jurisdiction_id=uuid.uuid4(),
        title="No water supply for three days",
        description="Complete water shortage in Vazirabad Lane 3.",
        locality="Vazirabad",
    )
    seen_sql: list[str] = []

    class _MissingIdemConn:
        def execute(self, sql: str, params=None):
            seen_sql.append(" ".join(sql.split()))
            if "FROM app.grievance_intake_idempotency" in sql:
                raise psycopg.errors.UndefinedTable("missing")
            return _FakeResult(None)

    @contextmanager
    def _conn_factory(_uid, settings=None):
        yield _MissingIdemConn()

    with pytest.raises(HTTPException) as exc_503:
        create_manual_grievance_idempotent(
            citizen,
            payload,
            Settings(),
            idempotency_key="client-key-001",
            conn_factory=_conn_factory,
        )
    assert exc_503.value.status_code == 503
    assert any("pg_advisory_xact_lock" in q for q in seen_sql)

    draft_id = str(uuid.uuid4())
    draft = CaseGrievanceDraftDTO(
        draft_id=draft_id,
        citizen_user_id=str(citizen.user_id),
        language_code="en",
        title="Streetlights out on Station Road",
        description="Streetlights have been offline for four nights.",
        suggested_category_id="CAT-ELEC-01",
        location=DraftLocationConfirmation(
            address_text="Station Road, Nanded",
            broad_locality="Station Road",
            citizen_confirmed=True,
        ),
    )
    with _DRAFT_STORE_LOCK:
        _DRAFT_STORE[draft_id] = draft
    existing_gid = uuid.uuid4()

    class _ReplayConn:
        def execute(self, sql: str, params=None):
            if "FROM app.grievance_intake_idempotency" in sql:
                import hashlib

                locality = (
                    draft.location.broad_locality or draft.location.address_text or "Nanded"
                ).strip()[:200] or "Nanded"
                digest = hashlib.sha256(
                    f"{draft.draft_id}:{draft.title}:{draft.description}:{locality}".encode()
                ).hexdigest()
                return _FakeResult((digest, existing_gid, "LS-2026-REPLAY"))
            if "INSERT INTO app.grievances" in sql:
                raise AssertionError("Must not insert duplicate grievance on matching draft replay")
            return _FakeResult(None)

    @contextmanager
    def _replay_rls(_uid, settings=None):
        yield _ReplayConn()

    with patch("app.features.ai_case.drafting_service.open_rls_transaction", _replay_rls):
        replayed = submit_draft_with_explicit_confirmation(
            citizen_user_id=str(citizen.user_id),
            draft_id=draft_id,
            confirmation=ExplicitSubmissionConfirmation(
                draft_id=draft_id,
                explicit_user_confirmed=True,
            ),
            settings=Settings(),
        )
    assert replayed.grievance_id == existing_gid
    assert replayed.grievance_reference == "LS-2026-REPLAY"


# ---------------------------------------------------------------------------
# O02 & O03: Multi-Dept Role Scoping, Closure Guard & Reopen cleared closed_at
# ---------------------------------------------------------------------------


def test_o02_o03_status_transition_scopes_role_per_department_and_clears_closed_at() -> None:
    dept_a = uuid.uuid4()
    dept_b = uuid.uuid4()
    gid = uuid.uuid4()
    hist_id = uuid.uuid4()
    now = datetime.now(UTC)

    class _ScopedConn:
        def __init__(self, target_dept: uuid.UUID, current_status: str):
            self.target_dept = target_dept
            self.current_status = current_status
            self.closed_at_cleared = False

        class _Cur:
            def __init__(self, outer):
                self._outer = outer
                self._row = None
                self._rows = []

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def execute(self, sql: str, params=None):
                if "FROM app.staff_assignments" in sql:
                    self._rows = [
                        ("officer", dept_a, None),
                        ("supervisor", dept_b, None),
                    ]
                    return self
                if "FROM app.grievances" in sql and "FOR UPDATE" in sql:
                    self._row = (
                        gid,
                        f"LS-2026-{self._outer.current_status[:3]}",
                        self._outer.current_status,
                        1,
                        False,
                        None,
                        now if self._outer.current_status == "CLOSED" else None,
                        self._outer.target_dept,
                        None,
                        False,
                    )
                    return self
                if "SELECT" in sql and "FROM app.grievances" in sql:
                    self._row = (
                        gid,
                        "LS-2026-OPT",
                        self._outer.current_status,
                        1,
                        False,
                        self._outer.target_dept,
                        None,
                        False,
                    )
                    return self
                if "UPDATE app.grievances" in sql:
                    if params and params[2] is None:
                        self._outer.closed_at_cleared = True
                    self._row = (2, now)
                    return self
                if "INSERT INTO app.grievance_status_history" in sql:
                    self._row = (hist_id, now)
                    return self
                self._row = None
                return self

            def fetchone(self):
                return self._row

            def fetchall(self):
                return self._rows

        def cursor(self):
            return self._Cur(self)

        def execute(self, sql: str, params=None):
            return self._Cur(self).execute(sql, params)

    officer_in_a = AuthenticatedCitizen(user_id=uuid.uuid4(), email="multi@loksuno.gov")

    # In dept_a, user is only an 'officer' -> RESOLVED/CLOSED disallowed from NEEDS_CLARIFICATION
    conn_a = _ScopedConn(dept_a, "NEEDS_CLARIFICATION")

    @contextmanager
    def _rls_a(_uid, settings=None):
        yield conn_a

    with patch("app.features.status_transitions.service.open_rls_transaction", _rls_a):
        opts = get_allowed_transitions(officer_in_a, "LS-2026-OPT", Settings())
        opt_targets = {o.to_status for o in opts.allowed_transitions}
        assert "CLOSED" not in opt_targets
        assert "RESOLVED" not in opt_targets

        with pytest.raises(HTTPException) as exc_403:
            apply_status_transition_in_tx(
                conn_a,
                grievance_lookup_sql="UPPER(g.tracking_ref) = UPPER(%s)",
                grievance_lookup_val="LS-2026-NEE",
                actor_user_id=officer_in_a.user_id,
                payload=TransitionRequest(to_status="CLOSED", safe_note="Closing without citizen"),
            )
        assert exc_403.value.status_code == 403

    # In dept_b, user is 'supervisor' -> REOPENED succeeds and clears closed_at = None
    conn_b = _ScopedConn(dept_b, "RESOLVED")
    with patch("app.features.status_transitions.service.record_audit_event"):
        res = apply_status_transition_in_tx(
            conn_b,
            grievance_lookup_sql="UPPER(g.tracking_ref) = UPPER(%s)",
            grievance_lookup_val="LS-2026-RES",
            actor_user_id=officer_in_a.user_id,
            payload=TransitionRequest(
                to_status="REOPENED",
                reason_code="RECURRING_FAULT",
                safe_note="Citizen proved recurring fault",
            ),
        )
    assert res.to_status == "REOPENED"
    assert res.closed_at is None
    assert conn_b.closed_at_cleared is True


# ---------------------------------------------------------------------------
# O04 & O09: Event Replay Honesty & Retention Strict Category/DB Errors
# ---------------------------------------------------------------------------


def test_o04_event_replay_avoids_current_status_leak_and_marks_degraded() -> None:
    actor_id = uuid.uuid4()
    gid = uuid.uuid4()
    t0 = datetime(2026, 11, 1, 10, 0, tzinfo=UTC)
    t1 = datetime(2026, 11, 2, 12, 0, tzinfo=UTC)

    class _ReplayCursor:
        def __init__(self, handler):
            self._handler = handler
            self._res = _FakeResult()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql: str, params=None):
            self._res = self._handler(sql, params)
            return self

        def fetchone(self):
            return self._res.fetchone()

        def fetchall(self):
            return self._res.fetchall()

    class _ReplayConn:
        def cursor(self):
            return _ReplayCursor(self.execute)

        def execute(self, sql: str, params=None):
            if "FROM app.grievances" in sql:
                # Current status is already RESOLVED, but initial state at t0 was SUBMITTED
                return _FakeResult(("LS-2026-RPL", t0, "RESOLVED", uuid.uuid4(), None))
            if "FROM app.grievance_status_history" in sql:
                return _FakeResult(
                    rows=[
                        (t0, None, "SUBMITTED", "citizen", "INTAKE", "Filed"),
                        (t1, "SUBMITTED", "IN_PROGRESS", "officer", "ACK", "Working"),
                    ]
                )
            if "FROM app.grievance_assignments" in sql:
                return _FakeResult(rows=[])
            return _FakeResult(rows=[])

    @contextmanager
    def _fake_rls(_uid, settings=None):
        yield _ReplayConn()

    with patch("app.features.event_replay.service.open_rls_transaction", _fake_rls):
        before = reconstruct_historical_state(actor_id, gid, t0 - timedelta(minutes=5), Settings())
        assert before.status_at_time == "PRE_CREATION"

        at_t0 = reconstruct_historical_state(actor_id, gid, t0 + timedelta(minutes=1), Settings())
        assert at_t0.status_at_time == "SUBMITTED"

    class _DegradedConn:
        def cursor(self):
            return _ReplayCursor(self.execute)

        def execute(self, sql: str, params=None):
            if "FROM app.grievances" in sql:
                return _FakeResult(("LS-2026-RPL", t0, "RESOLVED", uuid.uuid4(), None))
            if "FROM app.grievance_status_history" in sql:
                raise psycopg.errors.InsufficientPrivilege("denied")
            return _FakeResult(rows=[])

    @contextmanager
    def _degraded_rls(_uid, settings=None):
        yield _DegradedConn()

    with patch("app.features.event_replay.service.open_rls_transaction", _degraded_rls):
        timeline = get_operational_timeline(actor_id, gid, Settings())
        assert timeline.storage_mode == "degraded"
        assert timeline.events[0].payload["department_id"] is None
        recon = reconstruct_historical_state(actor_id, gid, t1, Settings())
        assert recon.storage_mode == "degraded"
        assert recon.department_id is None


def test_o09_retention_simulation_rejects_unsupported_category_and_db_errors() -> None:
    actor = AuthenticatedCitizen(user_id=uuid.uuid4(), email="sup@loksuno.gov")

    with pytest.raises(HTTPException) as exc_422:
        simulate_retention_run(
            actor.user_id,
            RetentionSimulationRequest(data_category="AUDIT_LOGS"),
            Settings(),
        )
    assert exc_422.value.status_code == 422

    class _BrokenRetentionCur:
        def __init__(self):
            self._last_sql = ""

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql: str, *_args, **_kwargs):
            self._last_sql = sql
            if "FROM app.grievance_attachments" in sql:
                raise psycopg.errors.UndefinedTable("missing legal hold table")
            return self

        def fetchone(self):
            if "FROM app.platform_admins" in self._last_sql:
                return (True,)
            return None

        def fetchall(self):
            return []

    class _BrokenRetentionConn:
        def cursor(self):
            return _BrokenRetentionCur()

    @contextmanager
    def _broken_rls(_uid, settings=None):
        yield _BrokenRetentionConn()

    with patch("app.features.retention_policies.service.open_rls_transaction", _broken_rls):
        with pytest.raises(HTTPException) as exc_503:
            simulate_retention_run(
                actor.user_id,
                RetentionSimulationRequest(data_category="EVIDENCE_ATTACHMENTS"),
                Settings(),
            )
        assert exc_503.value.status_code == 503


# ---------------------------------------------------------------------------
# O05 & O06: Unicode PDF Rendering & Cross-Dept Demotion Export Guard
# ---------------------------------------------------------------------------


def test_o05_o06_pdf_renders_unicode_wrapped_cells_and_blocks_demoted_supervisor() -> None:
    pdf_bytes = report_export_service.render_pdf_bytes(
        report_id="o15_department_performance",
        data_source="LIVE_OPERATIONAL",
        headers=["department_code", "department_name"],
        rows=[
            ["PWD", "सार्वजनिक बांधकाम विभाग — नांदेड रोड आणि पूल दुरुस्ती तपशील " * 3],
        ],
    )
    assert pdf_bytes.startswith(b"%PDF-")

    report_export_service.clear_export_store_for_tests()
    sup_id = uuid.uuid4()
    actor = AuthenticatedCitizen(user_id=sup_id, email="sup@loksuno.gov")
    export_id = uuid.uuid4()
    report_export_service._EXPORT_STORE[export_id] = report_export_service.StoredExportArtifact(
        export_id=export_id,
        owner_user_id=sup_id,
        report_id="o15_department_performance",
        export_format="csv",
        data_source="LIVE_OPERATIONAL",
        filename="loksuno-o15.csv",
        mime_type="text/csv; charset=utf-8",
        content=b"a,b\n1,2\n",
        row_count=1,
        sha256="0" * 64,
        selected_fields=["department_code", "department_name"],
        p1_audit_event_id=uuid.uuid4(),
        correlation_id="corr-1",
        created_at=datetime.now(UTC),
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
        is_cross_department=True,
    )

    @contextmanager
    def _fake_rls(_uid, settings=None):
        yield MagicMock()

    demoted_scope = [
        MagicMock(role="officer", department_id=uuid.uuid4()),
    ]
    with (
        patch("app.services.report_export_service.open_rls_transaction", _fake_rls),
        patch(
            "app.services.report_export_service._load_active_staff_scope",
            return_value=demoted_scope,
        ),
    ):
        with pytest.raises(HTTPException) as exc_403:
            report_export_service.download_export_artifact(
                actor,
                export_id,
                Settings(p6_export_policy_enabled=True),
            )
        assert exc_403.value.status_code == 403
    report_export_service.clear_export_store_for_tests()


# ---------------------------------------------------------------------------
# O07, O08 & O10: Approval Tail Checkpoint, Tool Validation, RAG Cache Bypass
# ---------------------------------------------------------------------------


def test_o07_pause_on_approval_preserves_trailing_tool_calls_in_checkpoint() -> None:
    from app.features.department_ai.action_policy_and_execution import ClaimedWorkItemExecution
    from app.features.department_ai.checkpoint_store import _InProcessCheckpointStore
    from app.features.department_ai.phase4_schemas import (
        AiActionApprovalRecord,
    )
    from app.features.department_ai.tools import PinnedToolExecutionContext

    dept_id = uuid.uuid4()
    gid = uuid.uuid4()
    wi_id = uuid.uuid4()
    run_id = uuid.uuid4()
    actor = AuthenticatedCitizen(user_id=uuid.uuid4(), email="worker@loksuno.gov")
    wi = DepartmentWorkItemRecord(
        id=wi_id,
        grievance_id=gid,
        department_id=dept_id,
        workflow_run_id=uuid.uuid4(),
        priority="HIGH",
        status="RUNNING",
        safe_summary="Investigate valve failure",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    store = _InProcessCheckpointStore()
    claim = ClaimedWorkItemExecution(
        claimed=True,
        block_reason=None,
        work_item=DepartmentWorkExecutionRecord(
            work_item=wi, tracking_ref="LS-2026-W7", tool_receipts=[]
        ),
        grievance_id=gid,
        grievance_version=1,
        grievance_status="ASSIGNED",
        is_sensitive=False,
        identity_hiding=False,
        auto_resolution_allowed=False,
        department_id=dept_id,
        source_department_id="WATER",
        employee_run_id=run_id,
        department_agent_id=uuid.uuid4(),
        published_revision_id=uuid.uuid4(),
        published_revision_number=1,
        workflow_run_id=wi.workflow_run_id,
        workflow_job_id=None,
        correlation_id=uuid.uuid4(),
        config_snapshot={
            "employee_name": "Water Helper",
            "tool_grants": [
                {"tool_name": "status.propose", "permission_mode": "require_approval"},
                {"tool_name": "case.get", "permission_mode": "allow"},
            ],
        },
        tool_context=PinnedToolExecutionContext(
            actor_user_id=actor.user_id,
            department_id=dept_id,
            source_department_id="WATER",
            scope_mode="department_all",
            allowed_jurisdiction_ids=(),
            employee_status="active",
            granted_tools={"status.propose": "require_approval", "case.get": "allow"},
            tool_scope_patterns={},
        ),
        checkpoint_store=store,
    )

    repo = MagicMock()
    repo.claim_work_item_execution.return_value = claim
    repo.is_work_execution_active.return_value = (True, None)
    repo.request_action_approval.return_value = AiActionApprovalRecord(
        id=uuid.uuid4(),
        work_item_id=wi_id,
        run_id=run_id,
        grievance_id=gid,
        department_id=dept_id,
        tool_name="status.propose",
        action_type="PROPOSE_STATUS_TRANSITION",
        target_id=str(gid),
        action_digest="a" * 64,
        action_payload={
            "ref_or_id": "LS-2026-W7",
            "to_status": "IN_PROGRESS",
            "rationale": "Start field inspection now",
        },
        expected_case_version=1,
        rationale="Start field inspection now",
        status="PENDING",
        execution_idempotency_key="approval:1",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )

    captured_checkpoint: dict[str, object] = {}

    def _finish(_uid, **kwargs):
        captured_checkpoint.update(kwargs["checkpoint_state"])
        return DepartmentWorkExecutionRecord(work_item=wi, tool_receipts=kwargs["tool_receipts"])

    repo.finish_work_item_execution.side_effect = _finish

    transport = MagicMock()
    transport.complete_turn.return_value = ModelTurnResponse(
        text="",
        tool_calls=[
            ModelToolCall(
                call_id="c1",
                tool_name="status.propose",
                arguments={
                    "ref_or_id": "LS-2026-W7",
                    "to_status": "IN_PROGRESS",
                    "rationale": "Start field inspection now",
                },
            ),
            ModelToolCall(
                call_id="c2",
                tool_name="case.get",
                arguments={"ref_or_id": "LS-2026-W7"},
            ),
        ],
    )

    svc = DepartmentWorkExecutionService(
        repo=repo,
        transport=transport,
        tool_executor=MagicMock(),
        settings=Settings(),
    )
    svc.execute_work_item(actor, wi_id)
    assert captured_checkpoint["has_remaining_steps"] is True
    assert captured_checkpoint["remaining_tool_call_count"] == 1
    assert captured_checkpoint["pending_tool_calls"][0]["call_id"] == "c2"  # type: ignore[index]


def test_o08_validate_tool_grants_rejects_require_approval_on_non_queue_tools() -> None:
    issues = validate_tool_grants(
        [
            ToolGrantInput(
                tool_name="case.get",
                permission_mode="require_approval",
                scope_patterns=[],
                constraints={},
            ),
            ToolGrantInput(
                tool_name="incident.propose_link",
                permission_mode="require_approval",
                scope_patterns=[],
                constraints={},
            ),
        ],
        ["grievance_triage"],
    )
    bad_codes = [i.code for i in issues]
    assert bad_codes.count("REQUIRE_APPROVAL_UNSUPPORTED_FOR_TOOL") == 2


def test_o10_knowledge_cache_hit_skips_chunk_loading() -> None:
    dept_id = uuid.uuid4()
    src_id = uuid.uuid4()
    actor_id = uuid.uuid4()
    now = datetime.now(UTC)
    src = DepartmentKnowledgeSourceRecord(
        id=src_id,
        department_id=dept_id,
        department_code="WATER",
        department_name="Water Supply",
        source_key="sop-valve",
        title="Valve Maintenance SOP",
        source_type="procedure",
        content_body="",
        content_sha256="b" * 64,
        version=1,
        access_classification="department_private",
        ingestion_status="indexed",
        embedding_model="static-deterministic-test",
        embedding_version="test-v1",
        embedding_dimensions=32,
        chunk_count=1,
        is_active=True,
        created_at=now,
        updated_at=now,
    )

    class _StubEmbedder:
        model_name = "static-deterministic-test"
        model_version = "test-v1"
        dimensions = 3

        def embed_texts(self, texts, task_type="RETRIEVAL_QUERY"):
            return [
                EmbeddingVector(
                    values=[1.0, 0.2, 0.1],
                    provider="test",
                    model_name=self.model_name,
                    model_version=self.model_version,
                    dimensions=self.dimensions,
                )
                for _ in texts
            ]

    embedder = _StubEmbedder()
    vec = [1.0, 0.2, 0.1]
    chunk = KnowledgeChunkRecord(
        id=uuid.uuid4(),
        source_id=src_id,
        department_id=dept_id,
        chunk_index=0,
        chunk_text="Replace leaking valve within 48 hours.",
        content_sha256="c" * 64,
        embedding_model=embedder.model_name,
        embedding_version=embedder.model_version,
        embedding_dimensions=embedder.dimensions,
        embedding_values=vec,
    )

    class _FastRepo:
        def __init__(self):
            self.chunk_calls = 0
            self.source_calls = 0

        def list_permitted_indexed_sources_for_staff(self, *_args, **_kwargs):
            self.source_calls += 1
            return [src]

        def list_permitted_indexed_chunks_for_staff(self, *_args, **_kwargs):
            self.chunk_calls += 1
            return [src], [chunk]

    repo = _FastRepo()
    svc1 = DepartmentKnowledgeService(repo=repo, embedder=embedder, settings=Settings())  # type: ignore[arg-type]
    svc2 = DepartmentKnowledgeService(repo=repo, embedder=embedder, settings=Settings())  # type: ignore[arg-type]

    first = svc1.retrieve_for_department(
        actor_id, department_id=dept_id, query="Replace leaking valve"
    )
    second = svc2.retrieve_for_department(
        actor_id, department_id=dept_id, query="Replace leaking valve"
    )
    assert first.cache_hit is False
    assert second.cache_hit is True
    assert repo.source_calls == 2
    assert repo.chunk_calls == 1


# ---------------------------------------------------------------------------
# A02 & A03: Invite Recovery Error & Email Batch/Attachment Isolation
# ---------------------------------------------------------------------------


def test_a02_admin_invite_reports_recovery_uid_on_partial_db_failure() -> None:
    actor = AuthenticatedCitizen(user_id=uuid.uuid4(), email="admin@loksuno.gov")
    invited_uid = uuid.uuid4()
    dept_id = uuid.uuid4()
    jur_id = uuid.uuid4()
    calls = {"tx": 0}

    class _Tx1Conn:
        def execute(self, sql: str, params=None):
            if "FROM app.platform_admins" in sql:
                return _FakeResult((True,))
            if "FROM app.departments" in sql:
                return _FakeResult((dept_id, jur_id))
            return _FakeResult(None)

    class _Tx2BrokenConn:
        def execute(self, sql: str, params=None):
            if "FROM app.platform_admins" in sql:
                return _FakeResult((True,))
            if "admin_appoint_officer" in sql:
                raise psycopg.errors.OperationalError("simulated tx2 connection drop")
            return _FakeResult(None)

    @contextmanager
    def _fake_rls(_uid, settings=None):
        calls["tx"] += 1
        yield _Tx1Conn() if calls["tx"] == 1 else _Tx2BrokenConn()

    invite_resp = httpx.Response(
        200,
        json={"id": str(invited_uid), "email": "new.officer@loksuno.gov"},
    )
    with (
        patch("app.services.admin_service.open_rls_transaction", _fake_rls),
        patch("app.services.admin_service.httpx.post", return_value=invite_resp),
    ):
        with pytest.raises(HTTPException) as exc_503:
            admin_service.invite_and_appoint_officer(
                actor,
                AdminInviteOfficerRequest(
                    email="new.officer@loksuno.gov",
                    source_department_id="PWD",
                    jurisdiction_code="NANDED",
                ),
                Settings(
                    supabase_url="https://proj.supabase.co",
                    supabase_secret_key="service-role-secret",
                ),
            )
    assert exc_503.value.status_code == 503
    assert str(invited_uid) in str(exc_503.value.detail)


def test_u09_rate_limiter_migration_defines_worker_rls_policy() -> None:
    sql_path = (
        Path(__file__).resolve().parents[2]
        / "supabase"
        / "migrations"
        / "20261206000100_public_rate_limit_windows.sql"
    )
    text = sql_path.read_text(encoding="utf-8")
    assert "ENABLE ROW LEVEL SECURITY" in text
    assert "CREATE POLICY backend_worker_rate_limit_access" in text
    assert "TO loksuno_service_worker" in text


def test_u01_resolution_explanation_avoids_contradiction_without_attachment() -> None:
    res = _handle_verify_resolution(
        ResolutionVerifyRequest(
            grievance_id=str(uuid.uuid4()),
            original_title="Broken water valve at market street",
            original_description="Water valve leaking heavily since Monday.",
            officer_resolution_notes="Replaced leaking water valve assembly at market street.",
            resolution_evidence_attached=False,
        ),
        MagicMock(),
        MagicMock(),
    )
    assert res.recommends_reopen_or_dispute is False
    assert "alongside a post-resolution attachment entry" not in res.citizen_explanation
    assert "no post-resolution attachment timestamp" in res.citizen_explanation.lower()


def test_o05_o06_pdf_fails_closed_on_font_error_and_restores_persisted_export_scope() -> None:
    with patch(
        "app.services.report_export_service.resolve_receipt_fonts",
        side_effect=RuntimeError("missing fonts"),
    ):
        with pytest.raises(HTTPException) as exc_pdf:
            report_export_service.render_pdf_bytes(
                report_id="o15_department_performance",
                data_source="LIVE_OPERATIONAL",
                headers=["department_code"],
                rows=[["नगर"]],
            )
        assert exc_pdf.value.status_code == 503

    report_export_service.clear_export_store_for_tests()
    owner_id = uuid.uuid4()
    dept_a = uuid.uuid4()
    dept_b = uuid.uuid4()
    export_id = uuid.uuid4()
    actor = AuthenticatedCitizen(user_id=owner_id, email="sup@loksuno.gov")
    now = datetime.now(UTC)

    class _FakeStorage:
        def __init__(self) -> None:
            self.download_calls = 0

        def download_object(self, **_kwargs):
            self.download_calls += 1
            return b"csv-bytes"

    storage = _FakeStorage()
    db_row = (
        owner_id,
        "v6_pivot_report",
        "csv",
        "LIVE_OPERATIONAL",
        2,
        "0" * 64,
        uuid.uuid4(),
        str(uuid.uuid4()),
        now,
        now + timedelta(minutes=15),
        "loksuno-v6.csv",
        "text/csv; charset=utf-8",
        ["row_key", "value"],
        "exports/test/v6.csv",
        True,
        dept_a,
        None,
    )

    class _DbConn:
        def execute(self, sql: str, params=None):
            if "FROM app.report_export_jobs" in sql:
                return _FakeResult(row=db_row)
            return _FakeResult()

    @contextmanager
    def _fake_rls(_uid, settings=None):
        yield _DbConn()

    transferred_supervisor = [
        MagicMock(role="supervisor", department_id=dept_b, jurisdiction_id=None)
    ]
    with (
        patch("app.services.report_export_service.open_rls_transaction", _fake_rls),
        patch(
            "app.services.report_export_service._load_active_staff_scope",
            return_value=transferred_supervisor,
        ),
    ):
        with pytest.raises(HTTPException) as exc_scope:
            report_export_service.download_export_artifact(
                actor,
                export_id,
                Settings(p6_export_policy_enabled=True, evidence_storage_bucket="bucket"),
                storage_gateway=storage,  # type: ignore[arg-type]
            )
        assert exc_scope.value.status_code == 403
        assert storage.download_calls == 0


def test_o07_single_tool_approval_resumes_from_checkpoint_to_completion() -> None:
    from app.features.department_ai.action_policy_and_execution import ClaimedWorkItemExecution
    from app.features.department_ai.checkpoint_store import _InProcessCheckpointStore
    from app.features.department_ai.phase4_schemas import AiActionApprovalRecord
    from app.features.department_ai.tools import PinnedToolExecutionContext

    dept_id = uuid.uuid4()
    gid = uuid.uuid4()
    wi_id = uuid.uuid4()
    run_id = uuid.uuid4()
    actor = AuthenticatedCitizen(user_id=uuid.uuid4(), email="worker@loksuno.gov")
    wi = DepartmentWorkItemRecord(
        id=wi_id,
        grievance_id=gid,
        department_id=dept_id,
        workflow_run_id=uuid.uuid4(),
        priority="HIGH",
        status="QUEUED_FOR_EMPLOYEE",
        safe_summary="Propose status and summarize",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    store = _InProcessCheckpointStore()

    def _make_claim(resuming: bool) -> ClaimedWorkItemExecution:
        return ClaimedWorkItemExecution(
            claimed=True,
            block_reason=None,
            work_item=DepartmentWorkExecutionRecord(
                work_item=wi, tracking_ref="LS-2026-RES7", tool_receipts=[]
            ),
            grievance_id=gid,
            grievance_version=1,
            grievance_status="ASSIGNED",
            is_sensitive=False,
            identity_hiding=False,
            auto_resolution_allowed=False,
            department_id=dept_id,
            source_department_id="WATER",
            employee_run_id=run_id,
            department_agent_id=uuid.uuid4(),
            published_revision_id=uuid.uuid4(),
            published_revision_number=1,
            workflow_run_id=wi.workflow_run_id,
            workflow_job_id=uuid.uuid4(),
            correlation_id=uuid.uuid4(),
            config_snapshot={
                "employee_name": "Water Helper",
                "tool_grants": [
                    {"tool_name": "status.propose", "permission_mode": "require_approval"}
                ],
            },
            tool_context=PinnedToolExecutionContext(
                actor_user_id=actor.user_id,
                department_id=dept_id,
                source_department_id="WATER",
                scope_mode="department_all",
                allowed_jurisdiction_ids=(),
                employee_status="active",
                granted_tools={"status.propose": "require_approval"},
                tool_scope_patterns={},
            ),
            checkpoint_store=store,
            resume_from_checkpoint=resuming,
        )

    repo = MagicMock()
    repo.claim_work_item_execution.side_effect = [_make_claim(False), _make_claim(True)]
    repo.is_work_execution_active.return_value = (True, None)
    repo.request_action_approval.return_value = AiActionApprovalRecord(
        id=uuid.uuid4(),
        work_item_id=wi_id,
        run_id=run_id,
        grievance_id=gid,
        department_id=dept_id,
        tool_name="status.propose",
        action_type="PROPOSE_STATUS_TRANSITION",
        target_id=str(gid),
        action_digest="b" * 64,
        action_payload={
            "ref_or_id": "LS-2026-RES7",
            "to_status": "IN_PROGRESS",
            "rationale": "Start repair",
        },
        expected_case_version=1,
        rationale="Start repair",
        status="PENDING",
        execution_idempotency_key="approval:res7",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )

    checkpoints: list[dict[str, object]] = []

    def _finish(_uid, **kwargs):
        checkpoints.append(dict(kwargs["checkpoint_state"]))
        wi.status = (
            "WAITING_FOR_REVIEW" if kwargs["status"] == "waiting_for_approval" else "COMPLETED"
        )
        return DepartmentWorkExecutionRecord(
            work_item=wi,
            result_summary=kwargs["result_summary"],
            tool_receipts=kwargs["tool_receipts"],
        )

    repo.finish_work_item_execution.side_effect = _finish

    transport = MagicMock()
    transport.complete_turn.side_effect = [
        ModelTurnResponse(
            text="",
            tool_calls=[
                ModelToolCall(
                    call_id="c1",
                    tool_name="status.propose",
                    arguments={
                        "ref_or_id": "LS-2026-RES7",
                        "to_status": "IN_PROGRESS",
                        "rationale": "Start repair",
                    },
                )
            ],
        ),
        ModelTurnResponse(text="Approved status applied; inspection work item completed."),
    ]

    svc = DepartmentWorkExecutionService(
        repo=repo,
        transport=transport,
        tool_executor=MagicMock(),
        settings=Settings(),
    )
    first_out = svc.execute_work_item(actor, wi_id)
    assert first_out.work_item.status == "WAITING_FOR_REVIEW"
    # Even with zero trailing tool_calls, next model turn is still pending!
    assert checkpoints[0]["has_remaining_steps"] is True

    # Simulate supervisor approval re-queuing and worker claiming without explicit resume flag
    wi.status = "QUEUED_FOR_EMPLOYEE"
    resumed_out = svc.execute_work_item(actor, wi_id, is_system_worker=True)
    assert resumed_out.work_item.status == "COMPLETED"
    assert "completed" in (resumed_out.result_summary or "").lower()
    # Second model call saw EXECUTED_AFTER_SUPERVISOR_APPROVAL
    resumed_msgs = transport.complete_turn.call_args_list[1].kwargs["messages"]
    assert any("EXECUTED_AFTER_SUPERVISOR_APPROVAL" in m.content for m in resumed_msgs)


def test_cors_preflight_allows_idempotency_key_and_actor_scope_headers() -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    client = TestClient(create_app(Settings()))
    resp = client.options(
        "/api/v1/grievances",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type,idempotency-key",
        },
    )
    assert resp.status_code == 200
    allowed = resp.headers.get("access-control-allow-headers", "").lower()
    assert "idempotency-key" in allowed

    resp_scope = client.options(
        "/api/v1/grievances",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type,x-actor-scope",
        },
    )
    assert resp_scope.status_code == 200
    assert "x-actor-scope" in resp_scope.headers.get("access-control-allow-headers", "").lower()
