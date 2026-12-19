"""Tests for B03 Conversational, Voice & Multilingual Grievance Drafting."""

from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.features.ai_case.provider import CaseProviderAdapter
from app.features.ai_case.runtime import get_case_orchestrator, reset_case_orchestrator
from app.main import create_app


class _DraftModelTransport:
    def complete(self, system_prompt: str, user_payload: str, timeout_seconds: float) -> str:
        payload = json.loads(user_payload)
        msg = payload["citizen_message"].lower()
        if "water" in msg or "pipe" in msg:
            return json.dumps(
                {
                    "title": "Water supply pipeline leakage",
                    "description": payload["citizen_message"],
                    "suggested_category_id": "CAT-WATER-01",
                    "suggested_subcategory": "Pipeline Leakage",
                    "suggested_department_code": "DEPT-WATER",
                    "suggested_priority": "HIGH",
                }
            )
        return json.dumps(
            {
                "title": "Road surface pothole report",
                "description": payload["citizen_message"],
                "suggested_category_id": "CAT-ROADS-01",
                "suggested_subcategory": "Road Surface Damage",
                "suggested_department_code": "DEPT-ROADS",
                "suggested_priority": "HIGH",
            }
        )


def _make_client(user_id: uuid.UUID | None = None, *, live_configured: bool = True) -> TestClient:
    reset_case_orchestrator()
    settings = Settings(
        llm_provider="gemini" if live_configured else "",
        llm_api_key="test-key" if live_configured else None,
        _env_file=None,
    )
    app = create_app(settings)
    if live_configured:
        get_case_orchestrator(settings).provider = CaseProviderAdapter(
            settings, transport=_DraftModelTransport()
        )
    citizen = AuthenticatedCitizen(user_id=user_id or uuid.uuid4(), email="cit@example.com")
    app.dependency_overrides[get_current_citizen] = lambda: citizen
    return TestClient(app)


def test_b03_conversational_approval_never_auto_submits() -> None:
    client = _make_client()
    prep = client.post(
        "/api/v1/ai/case/drafts/prepare",
        json={
            "language_code": "en",
            "citizen_message": (
                "Water pipe is leaking heavily on Station Road, that looks good please submit"
            ),
        },
    )
    assert prep.status_code == 200
    draft = prep.json()
    assert draft["requires_explicit_submission"] is True
    assert draft["is_submitted"] is False
    assert draft["suggested_category_id"] == "CAT-WATER-01"
    assert len(draft["missing_info_prompts"]) >= 1

    # Submitting with explicit_user_confirmed=False must fail validation (422)
    bad_submit = client.post(
        f"/api/v1/ai/case/drafts/{draft['draft_id']}/submit",
        json={"draft_id": draft["draft_id"], "explicit_user_confirmed": False},
    )
    assert bad_submit.status_code == 422


def test_b03_edit_reject_and_explicit_submit_flow() -> None:
    uid = uuid.uuid4()
    client = _make_client(uid)
    prep = client.post(
        "/api/v1/ai/case/drafts/prepare",
        json={
            "language_code": "mr",
            "citizen_message": "आमच्या भागात रस्त्यावर मोठा खड्डा आहे.",
            "location": {"address_text": "Shivaji Nagar, Nanded", "citizen_confirmed": True},
            "evidence_ids": ["ev-10"],
        },
    )
    assert prep.status_code == 200
    draft_id = prep.json()["draft_id"]

    edited = client.patch(
        f"/api/v1/ai/case/drafts/{draft_id}/fields",
        json={
            "field_name": "title",
            "action": "edited",
            "new_value": "Deep pothole on Shivaji Nagar main road",
        },
    )
    assert edited.status_code == 200
    assert edited.json()["title"] == "Deep pothole on Shivaji Nagar main road"
    assert edited.json()["field_states"]["title"] == "edited"

    # Cross-user access denied
    other_client = _make_client(uuid.uuid4())
    forbidden = other_client.post(
        f"/api/v1/ai/case/drafts/{draft_id}/submit",
        json={"draft_id": draft_id, "explicit_user_confirmed": True},
    )
    assert forbidden.status_code == 403

    # Owner explicit submission persists real grievance in Postgres (LS-2026-...)
    dept_id = uuid.uuid4()
    jur_id = uuid.uuid4()
    grievance_id = uuid.uuid4()
    hist_id = uuid.uuid4()
    now = datetime.now(UTC)
    executed_sql: list[str] = []

    class _FakeRes:
        def __init__(self, row=None, rows=None):
            self._row = row
            self._rows = rows or []

        def fetchone(self):
            return self._row

        def fetchall(self):
            return self._rows

    class _FakeConn:
        def execute(self, sql: str, params=None):
            executed_sql.append(" ".join(sql.split()))
            if "FROM app.user_profiles" in sql:
                return _FakeRes(("Aarav Deshmukh", "mr"))
            if "FROM app.category_master" in sql:
                return _FakeRes(
                    (
                        "CAT-ROADS-01",
                        "Roads & Bridges",
                        "Road Surface Damage",
                        dept_id,
                        "Public Works Department",
                        False,
                        7,
                        False,
                        False,
                        "HIGH",
                        True,
                    )
                )
            if "FROM app.jurisdictions" in sql or "FROM app.department_jurisdictions" in sql:
                return _FakeRes((jur_id, "Nanded"))
            if "FROM app.department_sla_calendars" in sql:
                return _FakeRes(("MAHARASHTRA-DEFAULT-V1", "Asia/Kolkata", [1, 2, 3, 4, 5], False))
            if "FROM app.holiday_calendars" in sql:
                return _FakeRes(rows=[])
            if "INSERT INTO app.grievances" in sql:
                return _FakeRes((grievance_id, str(params[0]), now, now))
            if "INSERT INTO app.grievance_status_history" in sql:
                return _FakeRes((hist_id, now))
            if "app.append_audit_event" in sql or "app.enqueue_grievance_classification_job" in sql:
                return _FakeRes((uuid.uuid4(),))
            return _FakeRes(None)

        @contextmanager
        def transaction(self):
            yield

    @contextmanager
    def _fake_rls(_uid, settings=None):
        yield _FakeConn()

    with patch("app.features.ai_case.drafting_service.open_rls_transaction", _fake_rls):
        submitted = client.post(
            f"/api/v1/ai/case/drafts/{draft_id}/submit",
            json={"draft_id": draft_id, "explicit_user_confirmed": True},
        )
    assert submitted.status_code == 200
    body = submitted.json()
    assert body["status"] == "SUBMITTED"
    assert body["grievance_id"] == str(grievance_id)
    assert body["grievance_reference"].startswith("LS-")
    assert not body["grievance_reference"].startswith("LS-AI-")
    assert any("INSERT INTO app.grievances" in s for s in executed_sql)
    assert any("INSERT INTO app.grievance_private_details" in s for s in executed_sql)
    assert any("INSERT INTO app.grievance_locations" in s for s in executed_sql)
    assert any("INSERT INTO app.grievance_status_history" in s for s in executed_sql)
    assert any("app.enqueue_grievance_classification_job" in s for s in executed_sql)


def test_b03_voice_transcribe_endpoint() -> None:
    client = _make_client()
    resp = client.post(
        "/api/v1/ai/case/drafts/voice-transcribe",
        json={
            "language_code": "hi",
            "audio_filename": "intake.webm",
            "fallback_transcript_hint": "स्टेशन रोड पर नाली बह रही है",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["language_code"] == "hi"
    assert "नाली" in data["transcript_text"]

    missing_hint = client.post(
        "/api/v1/ai/case/drafts/voice-transcribe",
        json={
            "language_code": "hi",
            "audio_filename": "intake.webm",
        },
    )
    assert missing_hint.status_code == 503
    assert "PROVIDER_UNCONFIGURED" in missing_hint.json()["detail"]
