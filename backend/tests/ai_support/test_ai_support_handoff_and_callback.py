"""Tests for A06 Human Support Handoff, Callback, Consent, Idempotency & Rep Queue."""

from __future__ import annotations

import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen
from app.features.ai_support.config import AiSupportSettings
from app.features.ai_support.dependencies import (
    get_ai_support_settings,
    get_handoff_repository,
    get_handoff_service,
    get_optional_citizen,
    get_support_session_manager,
    get_support_telemetry,
    require_support_representative,
)
from app.features.ai_support.handoff import InMemoryHandoffTicketRepository, SupportHandoffService
from app.features.ai_support.router import router as ai_support_router
from app.features.ai_support.session_manager import (
    InMemorySupportSessionRepository,
    SupportSessionManager,
)
from app.features.ai_support.telemetry import InMemoryTelemetryEmitter


def _build_handoff_app(
    *,
    citizen: AuthenticatedCitizen | None,
    rep_ids: set[str] | None = None,
) -> tuple[TestClient, InMemoryTelemetryEmitter]:
    app = FastAPI()
    app.include_router(ai_support_router, prefix="/api/v1")
    settings = AiSupportSettings(
        _env_file=None,
        provider="fake",
        rep_user_ids=",".join(rep_ids or set()),
    )
    sess_repo = InMemorySupportSessionRepository()
    sessions = SupportSessionManager(sess_repo, settings)
    telemetry = InMemoryTelemetryEmitter()
    h_repo = InMemoryHandoffTicketRepository()
    handoff = SupportHandoffService(h_repo, sessions, telemetry)

    app.dependency_overrides[get_ai_support_settings] = lambda: settings
    app.dependency_overrides[get_optional_citizen] = lambda: citizen
    app.dependency_overrides[get_support_session_manager] = lambda: sessions
    app.dependency_overrides[get_support_telemetry] = lambda: telemetry
    app.dependency_overrides[get_handoff_repository] = lambda: h_repo
    app.dependency_overrides[get_handoff_service] = lambda: handoff

    def _rep_dep():
        if citizen is None or str(citizen.user_id) not in (rep_ids or set()):
            from fastapi import HTTPException, status

            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Authorised support representative role required.",
            )
        return citizen

    app.dependency_overrides[require_support_representative] = _rep_dep
    return TestClient(app), telemetry


def test_a06_consent_idempotency_callback_cancel_and_rep_isolation() -> None:
    citizen_a = AuthenticatedCitizen(user_id=uuid.uuid4(), email="a@example.com")
    rep_user = AuthenticatedCitizen(user_id=uuid.uuid4(), email="rep@example.com")
    client_a, telemetry = _build_handoff_app(citizen=citizen_a, rep_ids={str(rep_user.user_id)})

    sess = client_a.post("/api/v1/ai/support/sessions", json={}).json()
    sid = sess["session_id"]

    # 1. Consent=False must be rejected
    no_consent = client_a.post(
        "/api/v1/ai/support/handoff",
        json={
            "session_id": sid,
            "consent_to_share_summary": False,
            "idempotency_key": "idem-handoff-001",
        },
    )
    assert no_consent.status_code == 422

    # 2. Consent=True creates QUEUED ticket; duplicate idempotency key returns same ticket_id
    h1 = client_a.post(
        "/api/v1/ai/support/handoff",
        json={
            "session_id": sid,
            "consent_to_share_summary": True,
            "preferred_language": "mr",
            "idempotency_key": "idem-handoff-001",
        },
    )
    assert h1.status_code == 201
    t1 = h1.json()
    assert t1["status"] == "QUEUED"
    assert "No live agent availability" in t1["honest_status_note"]

    h2 = client_a.post(
        "/api/v1/ai/support/handoff",
        json={
            "session_id": sid,
            "consent_to_share_summary": True,
            "preferred_language": "mr",
            "idempotency_key": "idem-handoff-001",
        },
    )
    assert h2.status_code == 201
    assert h2.json()["ticket_id"] == t1["ticket_id"]

    # 3. Callback request states honestly it is NOT a completed phone call
    cb = client_a.post(
        "/api/v1/ai/support/callback",
        json={
            "session_id": sid,
            "consent_to_share_summary": True,
            "contact_phone_or_hint": "9876543210",
            "preferred_time_window": "MORNING_9_12",
            "preferred_language": "hi",
            "idempotency_key": "idem-cb-0001",
        },
    )
    assert cb.status_code == 201
    assert cb.json()["status"] == "CALLBACK_SCHEDULED"
    assert "not a completed phone call" in cb.json()["honest_status_note"]

    # 4. Citizen cannot access representative queue (403)
    rep_denied = client_a.get("/api/v1/ai/support/rep/queue")
    assert rep_denied.status_code == 403

    # 5. Citizen can cancel their own ticket
    cancelled = client_a.post(f"/api/v1/ai/support/handoff/{t1['ticket_id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
