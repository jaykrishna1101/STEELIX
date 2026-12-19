"""Regression tests for citizen profile extensions and structured grievance details."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient
from psycopg import errors

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.features.ai_case.contracts import (
    CaseGrievanceDraftDTO,
    ExplicitSubmissionConfirmation,
)
from app.features.ai_support.schemas import PrefilledGrievanceDraft
from app.main import create_app
from app.schemas.citizen import (
    CreateGrievanceRequest,
    GrievanceDetailResponse,
    GrievanceStatusHistoryItem,
    UpdateCitizenProfileRequest,
)
from app.services.citizen_service import get_citizen_grievance_detail, upsert_citizen_profile
from app.services.grievance_intake_service import manual_payload_digest
from app.services.receipt_service import build_grievance_receipt_pdf


def test_profile_validation_normalization_and_utf8_preservation() -> None:
    """Phone & PIN normalize server-side; Marathi/Hindi names & localities stay UTF-8."""
    jur_id = uuid.uuid4()
    req = UpdateCitizenProfileRequest(
        display_name="प्रिया देशमुख",
        preferred_language="mr",
        contact_phone=" +91 (98765)-43210 ",
        home_jurisdiction_id=jur_id,
        home_locality=" शिवाजी नगर, नांदेड ",
        home_postal_code="431 602",
    )
    assert req.display_name == "प्रिया देशमुख"
    assert req.contact_phone == "+919876543210"
    assert req.home_locality == "शिवाजी नगर, नांदेड"
    assert req.home_postal_code == "431602"
    assert req.home_jurisdiction_id == jur_id

    # Clearing with empty strings converts to None cleanly
    cleared = UpdateCitizenProfileRequest(
        display_name="Priya Deshmukh",
        preferred_language="en",
        contact_phone="   ",
        home_jurisdiction_id=None,
        home_locality="",
        home_postal_code=" ",
    )
    assert cleared.contact_phone is None
    assert cleared.home_jurisdiction_id is None
    assert cleared.home_locality is None
    assert cleared.home_postal_code is None


def test_profile_rejects_invalid_phone_or_postal_code_via_api() -> None:
    """API rejects invalid contact phones and postal codes with 422."""
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="citizen@example.com")
    app = create_app(Settings(app_env="test", _env_file=None))
    app.dependency_overrides[get_current_citizen] = lambda: citizen
    client = TestClient(app)

    bad_phone = client.put(
        "/api/v1/me/profile",
        json={
            "display_name": "Asha Patil",
            "preferred_language": "en",
            "contact_phone": "0123",
        },
    )
    assert bad_phone.status_code == 422

    bad_pin = client.put(
        "/api/v1/me/profile",
        json={
            "display_name": "Asha Patil",
            "preferred_language": "en",
            "home_postal_code": "012345",
        },
    )
    assert bad_pin.status_code == 422

    role_escalation = client.put(
        "/api/v1/me/profile",
        json={
            "display_name": "Asha Patil",
            "preferred_language": "en",
            "account_role": "officer",
        },
    )
    assert role_escalation.status_code == 422


def test_upsert_profile_preserves_omitted_fields_and_clears_explicit_nulls() -> None:
    """Old-client payloads omitting optional fields preserve DB state; explicit nulls clear."""
    uid = uuid.uuid4()
    jur_id = uuid.uuid4()
    now = datetime.now(UTC)
    citizen = AuthenticatedCitizen(user_id=uid, email="citizen@example.com")
    settings = Settings(app_env="test", _env_file=None)

    db_state: dict[str, object] = {
        "display_name": "Rohan Kulkarni",
        "preferred_language": "en",
        "contact_phone": "+919876543210",
        "home_jurisdiction_id": jur_id,
        "home_locality": "Vazirabad",
        "home_postal_code": "431601",
    }

    class _FakeRes:
        def __init__(self, row=None):
            self._row = row

        def fetchone(self):
            return self._row

    class _FakeConn:
        def execute(self, sql: str, params=None):
            norm = " ".join(sql.split())
            if "FROM app.jurisdictions WHERE id =" in norm and "TALUKA" in norm:
                return _FakeRes((jur_id, "Nanded"))
            if "FROM app.jurisdictions WHERE id =" in norm:
                return _FakeRes(("Nanded",))
            if "INSERT INTO app.user_profiles" in norm:
                (
                    _uid,
                    dname,
                    lang,
                    phone,
                    hjur,
                    hloc,
                    hpin,
                    apply_phone,
                    apply_jur,
                    apply_loc,
                    apply_pin,
                ) = params
                db_state["display_name"] = dname
                db_state["preferred_language"] = lang
                if apply_phone:
                    db_state["contact_phone"] = phone
                if apply_jur:
                    db_state["home_jurisdiction_id"] = hjur
                if apply_loc:
                    db_state["home_locality"] = hloc
                if apply_pin:
                    db_state["home_postal_code"] = hpin
                return _FakeRes(
                    (
                        uid,
                        db_state["display_name"],
                        db_state["preferred_language"],
                        now,
                        now,
                        db_state["contact_phone"],
                        db_state["home_jurisdiction_id"],
                        db_state["home_locality"],
                        db_state["home_postal_code"],
                    )
                )
            if "app.append_audit_event" in norm:
                return _FakeRes((uuid.uuid4(),))
            return _FakeRes(None)

        @contextmanager
        def transaction(self):
            yield

    @contextmanager
    def _fake_rls(_uid, settings=None):
        yield _FakeConn()

    with patch("app.services.citizen_service.open_rls_transaction", _fake_rls):
        # 1. Legacy client sends only display_name and preferred_language -> fields preserved
        legacy_res = upsert_citizen_profile(
            citizen,
            UpdateCitizenProfileRequest(display_name="Rohan K.", preferred_language="mr"),
            settings,
        )
        assert legacy_res.contact_phone == "+919876543210"
        assert legacy_res.home_jurisdiction_id == jur_id
        assert legacy_res.home_taluka_name == "Nanded"
        assert legacy_res.home_locality == "Vazirabad"
        assert legacy_res.home_postal_code == "431601"
        assert legacy_res.home_district_name == "Nanded"
        assert legacy_res.home_state_name == "Maharashtra"

        # 2. Modern client explicitly clears optional fields -> cleared to None
        cleared_res = upsert_citizen_profile(
            citizen,
            UpdateCitizenProfileRequest(
                display_name="Rohan K.",
                preferred_language="en",
                contact_phone=None,
                home_jurisdiction_id=None,
                home_locality="",
                home_postal_code=None,
            ),
            settings,
        )
        assert cleared_res.contact_phone is None
        assert cleared_res.home_jurisdiction_id is None
        assert cleared_res.home_taluka_name is None
        assert cleared_res.home_locality is None
        assert cleared_res.home_postal_code is None


def test_upsert_profile_fails_closed_when_extended_columns_missing() -> None:
    """Writing new profile fields must return 503 if migration has not been applied."""
    uid = uuid.uuid4()
    citizen = AuthenticatedCitizen(user_id=uid, email="citizen@example.com")
    settings = Settings(app_env="test", _env_file=None)

    class _MissingColConn:
        def execute(self, sql: str, _params=None):
            if "INSERT INTO app.user_profiles" in sql:
                raise errors.UndefinedColumn("column contact_phone does not exist")
            return None

    @contextmanager
    def _fake_rls(_uid, settings=None):
        yield _MissingColConn()

    app = create_app(settings)
    app.dependency_overrides[get_current_citizen] = lambda: citizen
    client = TestClient(app)

    with patch("app.services.citizen_service.open_rls_transaction", _fake_rls):
        res = client.put(
            "/api/v1/me/profile",
            json={
                "display_name": "Asha Patil",
                "preferred_language": "en",
                "contact_phone": "9876543210",
            },
        )
    assert res.status_code == 503


def test_grievance_incident_details_validation_and_idempotency_digest() -> None:
    """Future dates rejected; structured incident details contribute to idempotency digest."""
    jur_id = uuid.uuid4()
    app = create_app(Settings(app_env="test", _env_file=None))
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="c@example.com")
    app.dependency_overrides[get_current_citizen] = lambda: citizen
    client = TestClient(app)

    tomorrow = (datetime.now(UTC).date() + timedelta(days=2)).isoformat()
    future_res = client.post(
        "/api/v1/grievances",
        json={
            "title": "Water contamination near tank",
            "category_id": "C003",
            "subcategory": "Pipeline leakage",
            "description": "Tap water has muddy sediment and foul smell since morning.",
            "jurisdiction_id": str(jur_id),
            "locality": "Shivaji Nagar",
            "incident_date": tomorrow,
        },
    )
    assert future_res.status_code == 422

    req_a = CreateGrievanceRequest(
        title="Water contamination near tank",
        category_id="C003",
        subcategory="Pipeline leakage",
        description="Tap water has muddy sediment and foul smell since morning.",
        jurisdiction_id=jur_id,
        locality="Shivaji Nagar",
        incident_date=date(2026, 12, 1),
        incident_duration="days_1_7",
        reference_number="APP-2026-881",
        desired_outcome="Inspect feeder valve and flush distribution line.",
    )
    req_b = req_a.model_copy(update={"reference_number": "APP-2026-999"})
    assert manual_payload_digest(req_a) != manual_payload_digest(req_b)


def test_receipt_and_officer_detail_include_incident_fields_without_profile_pii_leak() -> None:
    """PDF receipts and officer details show incident fields cleanly without profile PII."""
    uid = uuid.uuid4()
    gid = uuid.uuid4()
    dept_id = uuid.uuid4()
    taluka_id = uuid.uuid4()
    actor_id = uuid.uuid4()
    now = datetime.now(UTC)

    detail = GrievanceDetailResponse(
        id=gid,
        tracking_ref="LS-2026-INC0001",
        title="Broken drainage cover on main road",
        description="Concrete storm drain slab collapsed near vegetable market.",
        category_id="C001",
        category_name="Roads and Infrastructure",
        subcategory="Drain slab damage",
        department_name="Public Works Department",
        taluka_name="Nanded",
        locality="Wazirabad",
        canonical_status="SUBMITTED",
        status_label="Submitted",
        priority="HIGH",
        is_sensitive=False,
        identity_hiding=False,
        sla_days=5,
        sla_due_at=now + timedelta(days=5),
        created_at=now,
        updated_at=now,
        status_history=[
            GrievanceStatusHistoryItem(
                id=uuid.uuid4(),
                from_status=None,
                to_status="SUBMITTED",
                to_status_label="Submitted",
                actor_kind="citizen",
                reason_code="CITIZEN_SUBMITTED",
                safe_note="Submitted",
                created_at=now,
            )
        ],
        incident_date=date(2026, 12, 2),
        incident_duration="weeks_1_4",
        reference_number="WARD-COMP-104",
        desired_outcome="Replace reinforced slab cover and clear silt.",
    )
    from app.schemas.citizen import CitizenProfileResponse

    profile = CitizenProfileResponse(
        id=uid,
        email="citizen@example.com",
        display_name="Meera Jadhav",
        preferred_language="en",
        profile_complete=True,
        contact_phone="+919876543210",
        home_locality="CIDCO Home Colony",
        home_postal_code="431603",
    )
    pdf_bytes = build_grievance_receipt_pdf(detail=detail, profile=profile, language="en")
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 1000

    # Officer detail endpoint returns structured grievance fields & respects identity hiding
    scope_rows = [
        (uuid.uuid4(), "officer", dept_id, "ROADS", "Public Works", taluka_id, "Nanded", True)
    ]
    detail_row = (
        gid,
        "LS-2026-INC0001",
        detail.title,
        detail.description,
        "ASSIGNED",
        "HIGH",
        1,
        "C001",
        detail.category_name,
        detail.subcategory,
        dept_id,
        detail.department_name,
        taluka_id,
        "Nanded",
        "Wazirabad",
        actor_id,
        False,
        True,  # identity_hiding=True
        now + timedelta(days=5),
        None,
        now,
        now,
        None,
        None,
        date(2026, 12, 2),
        "weeks_1_4",
        "WARD-COMP-104",
        "Replace reinforced slab cover and clear silt.",
    )

    class _OfficerRes:
        def __init__(self, *, rows=None, row=None):
            self._rows = rows or []
            self._row = row

        def fetchall(self):
            return self._rows

        def fetchone(self):
            return self._row

    class _OfficerCursor:
        def __init__(self, responses):
            self._responses = responses
            self._cur = None

        def execute(self, _sql: str, _params=None):
            self._cur = self._responses.pop(0)

        def fetchall(self):
            return self._cur.fetchall()

        def fetchone(self):
            return self._cur.fetchone()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class _OfficerConn:
        def __init__(self):
            self._responses = [_OfficerRes(rows=scope_rows), _OfficerRes(row=detail_row)]

        def cursor(self):
            return _OfficerCursor(self._responses)

    app = create_app(Settings(app_env="test", _env_file=None))
    app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
        user_id=actor_id, email="officer@example.com"
    )
    client = TestClient(app)

    @contextmanager
    def _fake_officer_rls(_uid, settings=None):
        yield _OfficerConn()

    with patch("app.features.officer_dashboard.service.open_rls_transaction", _fake_officer_rls):
        off_res = client.get("/api/v1/officer/grievances/LS-2026-INC0001")

    assert off_res.status_code == 200
    body = off_res.json()
    assert body["incident_date"] == "2026-12-02"
    assert body["incident_duration"] == "weeks_1_4"
    assert body["reference_number"] == "WARD-COMP-104"
    assert body["desired_outcome"] == "Replace reinforced slab cover and clear silt."
    assert body["private_details"] is None
    assert "contact_phone" not in body
    assert "home_locality" not in body
    assert "home_postal_code" not in body


def test_citizen_detail_legacy_column_read_fallback_works() -> None:
    """Citizen grievance detail cleanly degrades if extended columns do not exist yet."""
    uid = uuid.uuid4()
    gid = uuid.uuid4()
    now = datetime.now(UTC)
    citizen = AuthenticatedCitizen(user_id=uid, email="citizen@example.com")
    settings = Settings(app_env="test", _env_file=None)

    class _FakeRes:
        def __init__(self, *, row=None, rows=None):
            self._row = row
            self._rows = rows or []

        def fetchone(self):
            return self._row

        def fetchall(self):
            return self._rows

    class _FakeConn:
        def execute(self, sql: str, _params=None):
            if "FROM app.grievances" in sql and "g.incident_date" in sql:
                raise errors.UndefinedColumn("column g.incident_date does not exist")
            if "FROM app.grievances" in sql:
                return _FakeRes(
                    row=(
                        gid,
                        "LS-2026-OLD001",
                        "Legacy grievance",
                        "Legacy grievance description",
                        "C003",
                        "Water Supply",
                        "Pipeline leakage",
                        "Water Supply Department",
                        "Nanded",
                        "Wazirabad",
                        "SUBMITTED",
                        "HIGH",
                        False,
                        False,
                        3,
                        now + timedelta(days=3),
                        now,
                        now,
                    )
                )
            return _FakeRes(row=None, rows=[])

    @contextmanager
    def _fake_rls(_uid, settings=None):
        yield _FakeConn()

    with patch("app.services.citizen_service.open_rls_transaction", _fake_rls):
        res = get_citizen_grievance_detail(citizen, "LS-2026-OLD001", settings)
    assert res.tracking_ref == "LS-2026-OLD001"
    assert res.incident_date is None
    assert res.incident_duration is None


def test_ai_case_and_ai_support_contracts_carry_optional_incident_fields() -> None:
    """AI case confirmation and Sahayak prefill schemas support new structured fields cleanly."""
    draft_dto = CaseGrievanceDraftDTO(
        citizen_user_id="user-1",
        title="Broken streetlight",
        description="Streetlight outside ward office dark for two weeks.",
        incident_date=date(2026, 11, 25),
        incident_duration="weeks_1_4",
        reference_number="ELEC-912",
        desired_outcome="Replace faulty LED luminaire.",
    )
    assert draft_dto.incident_duration == "weeks_1_4"

    confirm = ExplicitSubmissionConfirmation(
        draft_id=draft_dto.draft_id,
        explicit_user_confirmed=True,
        reference_number=" ELEC-912 ",
        desired_outcome=" Replace faulty LED luminaire. ",
    )
    assert confirm.reference_number == "ELEC-912"
    assert confirm.desired_outcome == "Replace faulty LED luminaire."

    prefill = PrefilledGrievanceDraft(
        title="Broken streetlight",
        description="Streetlight dark for 2 weeks",
        incident_date="2026-11-25",
        incident_duration="weeks_1_4",
        reference_number="ELEC-912",
        desired_outcome="Replace bulb",
        ready_to_prefill=True,
    )
    assert prefill.incident_date == "2026-11-25"
    assert prefill.desired_outcome == "Replace bulb"


def test_sahayak_prompt_grounding_fallback_and_guidance_include_new_fields() -> None:
    """Sahayak prompt, grounding, fallback synthesis, and guidance cover new optional fields."""
    from app.features.ai_support.catalog_grounding import CatalogSnapshot, ground_grievance_draft
    from app.features.ai_support.guardrails import build_system_prompt
    from app.features.ai_support.guidance_planner import APP_FEATURE_FACTS
    from app.features.ai_support.langgraph_agent import _synthesize_grievance_draft

    prompt = build_system_prompt("en")
    for field_name in (
        "incident_date",
        "incident_duration",
        "reference_number",
        "desired_outcome",
    ):
        assert field_name in prompt

    tomorrow = (datetime.now(UTC).date() + timedelta(days=2)).isoformat()
    dirty_draft = PrefilledGrievanceDraft(
        title="Broken streetlight",
        description="Streetlight broken for weeks",
        incident_date=tomorrow,
        incident_duration="recurring",
        reference_number="  APP-2026-881  ",
        desired_outcome="  Replace faulty LED lamp  ",
        ready_to_prefill=True,
    )
    grounded = ground_grievance_draft(dirty_draft, CatalogSnapshot())
    assert grounded.incident_date is None
    assert grounded.incident_duration == "ongoing"
    assert grounded.reference_number == "APP-2026-881"
    assert grounded.desired_outcome == "Replace faulty LED lamp"

    synthesized = _synthesize_grievance_draft(
        "Water pipe leaking since 2026-12-01 for 2 weeks, reference APP-2026-881"
    )
    assert synthesized is not None
    assert synthesized.incident_date == "2026-12-01"
    assert synthesized.incident_duration == "weeks_1_4"
    assert synthesized.reference_number == "APP-2026-881"

    submission_fact = next(
        f for f in APP_FEATURE_FACTS if f["feature_id"] == "grievance_submission"
    )
    assert "citizen.grievance_saved_location" in submission_fact["controls"]
    assert "citizen.grievance_details_optional" in submission_fact["controls"]
    assert "citizen.grievance.submit" in submission_fact["controls"]
