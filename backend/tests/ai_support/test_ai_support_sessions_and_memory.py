"""Session ownership, anonymous token hashing, TTL expiry, and bounded memory tests (A01)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.core.auth import AuthenticatedCitizen
from app.features.ai_support.config import AiSupportSettings
from app.features.ai_support.errors import SupportErrorCode, SupportRuntimeError
from app.features.ai_support.memory import BoundedMemoryManager
from app.features.ai_support.schemas import (
    ConversationState,
    CreateSupportSessionRequest,
    SupportMessageRecord,
)
from app.features.ai_support.session_manager import (
    InMemorySupportSessionRepository,
    SupportSessionManager,
    hash_session_token,
)


def test_authenticated_session_ownership_and_resume() -> None:
    repo = InMemorySupportSessionRepository()
    mgr = SupportSessionManager(repo, AiSupportSettings())
    citizen_a = AuthenticatedCitizen(user_id=uuid.uuid4(), email="a@example.com")
    citizen_b = AuthenticatedCitizen(user_id=uuid.uuid4(), email="b@example.com")

    created = mgr.create_session(
        CreateSupportSessionRequest(preferred_language="hi"), citizen=citizen_a
    )
    assert created.owner_type == "citizen"
    assert created.anonymous_session_token is None

    loaded = mgr.load_owned_session(created.session_id, citizen=citizen_a, anon_token=None)
    assert loaded.owner_user_id == citizen_a.user_id

    # Cross-citizen access rejected uniformly
    with pytest.raises(SupportRuntimeError) as exc_info:
        mgr.load_owned_session(created.session_id, citizen=citizen_b, anon_token=None)
    assert exc_info.value.code == SupportErrorCode.SESSION_FORBIDDEN

    # Anonymous caller cannot access citizen session
    with pytest.raises(SupportRuntimeError) as exc_anon:
        mgr.load_owned_session(created.session_id, citizen=None, anon_token=None)
    assert exc_anon.value.code == SupportErrorCode.SESSION_FORBIDDEN


def test_anonymous_session_stores_only_token_hash_and_enforces_token() -> None:
    repo = InMemorySupportSessionRepository()
    mgr = SupportSessionManager(repo, AiSupportSettings())

    created = mgr.create_session(CreateSupportSessionRequest(), citizen=None)
    assert created.owner_type == "anonymous"
    assert created.anonymous_session_token is not None

    stored = repo.get_session(created.session_id)
    assert stored is not None
    assert stored.anon_token_hash == hash_session_token(created.anonymous_session_token)
    assert stored.anon_token_hash != created.anonymous_session_token

    loaded = mgr.load_owned_session(
        created.session_id,
        citizen=None,
        anon_token=created.anonymous_session_token,
    )
    assert loaded.session_id == created.session_id

    with pytest.raises(SupportRuntimeError) as exc_wrong:
        mgr.load_owned_session(created.session_id, citizen=None, anon_token="wrong-token")
    assert exc_wrong.value.code == SupportErrorCode.SESSION_FORBIDDEN


def test_session_ttl_expiration_for_auth_and_anonymous() -> None:
    repo = InMemorySupportSessionRepository()
    mgr = SupportSessionManager(
        repo, AiSupportSettings(auth_session_ttl_hours=24, anon_session_ttl_hours=2)
    )
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="c@example.com")
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)

    auth_sess = mgr.create_session(CreateSupportSessionRequest(), citizen=citizen, now=t0)
    anon_sess = mgr.create_session(CreateSupportSessionRequest(), citizen=None, now=t0)

    # Valid before TTL
    mgr.load_owned_session(
        anon_sess.session_id,
        citizen=None,
        anon_token=anon_sess.anonymous_session_token,
        now=t0 + timedelta(hours=1, minutes=59),
    )

    # Anonymous expires at 2h
    with pytest.raises(SupportRuntimeError) as exc_anon:
        mgr.load_owned_session(
            anon_sess.session_id,
            citizen=None,
            anon_token=anon_sess.anonymous_session_token,
            now=t0 + timedelta(hours=2, minutes=1),
        )
    assert exc_anon.value.code == SupportErrorCode.SESSION_EXPIRED

    # Authenticated still valid at 23h, expires at 24h
    mgr.load_owned_session(
        auth_sess.session_id, citizen=citizen, anon_token=None, now=t0 + timedelta(hours=23)
    )
    with pytest.raises(SupportRuntimeError) as exc_auth:
        mgr.load_owned_session(
            auth_sess.session_id,
            citizen=citizen,
            anon_token=None,
            now=t0 + timedelta(hours=24, minutes=1),
        )
    assert exc_auth.value.code == SupportErrorCode.SESSION_EXPIRED


def test_bounded_memory_enforces_20_turns_and_token_limit() -> None:
    mgr = BoundedMemoryManager(max_turns=20, max_tokens=200)
    sid = uuid.uuid4()
    now = datetime.now(UTC)

    messages = [
        SupportMessageRecord(
            message_id=uuid.uuid4(),
            session_id=sid,
            turn_index=i,
            role="citizen" if i % 2 == 0 else "assistant",
            content=f"Turn {i}: " + ("civic support context " * 8),
            language="en",
            created_at=now,
        )
        for i in range(30)
    ]

    window = mgr.build_context_window(messages, ConversationState())
    assert len(window.messages) <= 20
    assert window.estimated_tokens <= 200
    assert window.truncated_turns == 30 - len(window.messages)


def test_same_chat_allows_drafting_second_grievance_without_leaking_prior_draft() -> None:
    """Drafting a second grievance in the same chat resets prior draft_state and context."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.features.ai_support.config import AiSupportSettings
    from app.features.ai_support.dependencies import (
        get_optional_citizen,
        get_support_orchestrator,
        get_support_provider,
        get_support_session_manager,
        get_support_session_repository,
        get_support_telemetry,
        get_support_tool_registry,
    )
    from app.features.ai_support.orchestrator import CitizenSupportOrchestrator, SupportRateLimiter
    from app.features.ai_support.provider import FakeSupportProvider, SupportLLMResponse
    from app.features.ai_support.router import router as ai_support_router
    from app.features.ai_support.telemetry import InMemoryTelemetryEmitter
    from app.features.ai_support.tool_registry import SupportToolRegistry

    seen_prompts: list[str] = []

    def responder(req):
        seen_prompts.append(req.system_prompt)
        lower = req.user_message.lower()
        if "water" in lower:
            return SupportLLMResponse(
                intent="support.submission_guidance",
                confidence_band="high",
                reply="Prepared water leak draft.",
                language="en",
                draft_stage="ready_to_prefill",
                client_action="prefill_grievance_form",
                known_facts={"issue": "water pipe leak", "locality": "Dharampeth"},
            )
        return SupportLLMResponse(
            intent="support.submission_guidance",
            confidence_band="high",
            reply="Prepared streetlight draft.",
            language="en",
            draft_stage="ready_to_prefill",
            client_action="prefill_grievance_form",
            known_facts={"issue": "street light off"},
        )

    app = FastAPI()
    app.include_router(ai_support_router, prefix="/api/v1")
    settings = AiSupportSettings(_env_file=None, provider="fake", model="fake-test")
    repo = InMemorySupportSessionRepository()
    sessions = SupportSessionManager(repo, settings)
    telemetry = InMemoryTelemetryEmitter()
    tools = SupportToolRegistry()
    provider = FakeSupportProvider(responder)
    orch = CitizenSupportOrchestrator(
        settings=settings,
        session_manager=sessions,
        memory_manager=BoundedMemoryManager(),
        provider=provider,
        tool_registry=tools,
        telemetry=telemetry,
        rate_limiter=SupportRateLimiter(max_requests=30, window_seconds=60),
    )
    app.dependency_overrides[get_optional_citizen] = lambda: None
    app.dependency_overrides[get_support_session_repository] = lambda: repo
    app.dependency_overrides[get_support_session_manager] = lambda: sessions
    app.dependency_overrides[get_support_telemetry] = lambda: telemetry
    app.dependency_overrides[get_support_tool_registry] = lambda: tools
    app.dependency_overrides[get_support_provider] = lambda: provider
    app.dependency_overrides[get_support_orchestrator] = lambda: orch

    client = TestClient(app)
    ses = client.post("/api/v1/ai/support/sessions", json={})
    sid = ses.json()["session_id"]
    hdrs = {"X-Support-Session-Token": ses.json()["anonymous_session_token"]}

    first = client.post(
        f"/api/v1/ai/support/sessions/{sid}/messages",
        json={"content": "There is a water pipe leak in Dharampeth since yesterday"},
        headers=hdrs,
    )
    assert first.status_code == 200
    assert first.json()["grievance_draft"] is not None

    second = client.post(
        f"/api/v1/ai/support/sessions/{sid}/messages",
        json={"content": "Draft another grievance: my street light is off on my home street"},
        headers=hdrs,
    )
    assert second.status_code == 200
    second_draft = second.json()["grievance_draft"]
    assert second_draft is not None
    assert second_draft["ready_to_prefill"] is True
    assert "water" not in second_draft["description"].lower()
    assert "dharampeth" not in second_draft["locality"].lower()
    assert "NEW GRIEVANCE DRAFT REQUEST" in seen_prompts[-1]


def test_explicit_one_shot_draft_prompt_emits_ready_draft_even_if_llm_asks_qa() -> None:
    """Explicit 'Draft a formal grievance...' prompt should still produce a ready draft."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.features.ai_support.config import AiSupportSettings
    from app.features.ai_support.dependencies import (
        get_optional_citizen,
        get_support_orchestrator,
        get_support_provider,
        get_support_session_manager,
        get_support_session_repository,
        get_support_telemetry,
        get_support_tool_registry,
    )
    from app.features.ai_support.orchestrator import CitizenSupportOrchestrator, SupportRateLimiter
    from app.features.ai_support.provider import FakeSupportProvider, SupportLLMResponse
    from app.features.ai_support.router import router as ai_support_router
    from app.features.ai_support.telemetry import InMemoryTelemetryEmitter
    from app.features.ai_support.tool_registry import SupportToolRegistry

    def qa_only_responder(_req):
        return SupportLLMResponse(
            intent="support.submission_guidance",
            confidence_band="high",
            reply="Could you tell me your Taluka and incident date?",
            language="en",
            draft_stage="gathering_info",
            clarification_needed=True,
        )

    app = FastAPI()
    app.include_router(ai_support_router, prefix="/api/v1")
    settings = AiSupportSettings(_env_file=None, provider="fake", model="fake-test")
    repo = InMemorySupportSessionRepository()
    sessions = SupportSessionManager(repo, settings)
    telemetry = InMemoryTelemetryEmitter()
    tools = SupportToolRegistry()
    provider = FakeSupportProvider(qa_only_responder)
    orch = CitizenSupportOrchestrator(
        settings=settings,
        session_manager=sessions,
        memory_manager=BoundedMemoryManager(),
        provider=provider,
        tool_registry=tools,
        telemetry=telemetry,
        rate_limiter=SupportRateLimiter(max_requests=30, window_seconds=60),
    )
    app.dependency_overrides[get_optional_citizen] = lambda: None
    app.dependency_overrides[get_support_session_repository] = lambda: repo
    app.dependency_overrides[get_support_session_manager] = lambda: sessions
    app.dependency_overrides[get_support_telemetry] = lambda: telemetry
    app.dependency_overrides[get_support_tool_registry] = lambda: tools
    app.dependency_overrides[get_support_provider] = lambda: provider
    app.dependency_overrides[get_support_orchestrator] = lambda: orch

    client = TestClient(app)
    ses = client.post("/api/v1/ai/support/sessions", json={})
    sid = ses.json()["session_id"]
    hdrs = {"X-Support-Session-Token": ses.json()["anonymous_session_token"]}

    res = client.post(
        f"/api/v1/ai/support/sessions/{sid}/messages",
        json={
            "content": (
                "Draft a formal grievance for this civic issue: "
                '"My street light is off on my home street". '
                "Format strictly with **Title:** <specific title>, **Description:** <detailed>, "
                "and **Suggested Department:** <department name>."
            )
        },
        headers=hdrs,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["grievance_draft"] is not None
    assert body["grievance_draft"]["ready_to_prefill"] is True
    assert body["client_action"] == "prefill_grievance_form"


def test_casual_chat_turn_after_draft_does_not_retrigger_grievance_prefill() -> None:
    """Casual greetings/remarks after a draft must not emit a grievance_draft or prefill."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.features.ai_support.config import AiSupportSettings
    from app.features.ai_support.dependencies import (
        get_optional_citizen,
        get_support_orchestrator,
        get_support_provider,
        get_support_session_manager,
        get_support_session_repository,
        get_support_telemetry,
        get_support_tool_registry,
    )
    from app.features.ai_support.orchestrator import CitizenSupportOrchestrator, SupportRateLimiter
    from app.features.ai_support.provider import FakeSupportProvider, SupportLLMResponse
    from app.features.ai_support.router import router as ai_support_router
    from app.features.ai_support.telemetry import InMemoryTelemetryEmitter
    from app.features.ai_support.tool_registry import SupportToolRegistry

    def sticky_responder(req):
        # Simulate an LLM that mistakenly keeps emitting ready_to_prefill on "hi"
        return SupportLLMResponse(
            intent="support.submission_guidance",
            confidence_band="high",
            reply="Hello! How can I help you?",
            language="en",
            draft_stage="ready_to_prefill",
            client_action="prefill_grievance_form",
        )

    app = FastAPI()
    app.include_router(ai_support_router, prefix="/api/v1")
    settings = AiSupportSettings(_env_file=None, provider="fake", model="fake-test")
    repo = InMemorySupportSessionRepository()
    sessions = SupportSessionManager(repo, settings)
    telemetry = InMemoryTelemetryEmitter()
    tools = SupportToolRegistry()
    provider = FakeSupportProvider(sticky_responder)
    orch = CitizenSupportOrchestrator(
        settings=settings,
        session_manager=sessions,
        memory_manager=BoundedMemoryManager(),
        provider=provider,
        tool_registry=tools,
        telemetry=telemetry,
        rate_limiter=SupportRateLimiter(max_requests=30, window_seconds=60),
    )
    app.dependency_overrides[get_optional_citizen] = lambda: None
    app.dependency_overrides[get_support_session_repository] = lambda: repo
    app.dependency_overrides[get_support_session_manager] = lambda: sessions
    app.dependency_overrides[get_support_telemetry] = lambda: telemetry
    app.dependency_overrides[get_support_tool_registry] = lambda: tools
    app.dependency_overrides[get_support_provider] = lambda: provider
    app.dependency_overrides[get_support_orchestrator] = lambda: orch

    client = TestClient(app)
    ses = client.post("/api/v1/ai/support/sessions", json={})
    sid = ses.json()["session_id"]
    hdrs = {"X-Support-Session-Token": ses.json()["anonymous_session_token"]}

    first = client.post(
        f"/api/v1/ai/support/sessions/{sid}/messages",
        json={"content": "My street light is off on my home street"},
        headers=hdrs,
    )
    assert first.status_code == 200
    assert first.json()["grievance_draft"] is not None

    casual = client.post(
        f"/api/v1/ai/support/sessions/{sid}/messages",
        json={"content": "hi"},
        headers=hdrs,
    )
    assert casual.status_code == 200
    assert casual.json()["grievance_draft"] is None
    assert casual.json()["client_action"] == "none"
