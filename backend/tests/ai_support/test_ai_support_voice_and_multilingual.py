"""Tests for A04 multilingual language detection and ElevenLabs voice support."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.features.ai_support.config import AiSupportSettings
from app.features.ai_support.dependencies import (
    get_optional_citizen,
    get_support_orchestrator,
    get_support_session_manager,
    get_support_speech_provider,
    get_support_telemetry,
)
from app.features.ai_support.errors import SupportErrorCode, SupportRuntimeError
from app.features.ai_support.language import (
    detect_explicit_language_switch,
    detect_utterance_language,
)
from app.features.ai_support.memory import BoundedMemoryManager
from app.features.ai_support.orchestrator import CitizenSupportOrchestrator, SupportRateLimiter
from app.features.ai_support.provider import FakeSupportProvider, SupportLLMResponse
from app.features.ai_support.router import router as ai_support_router
from app.features.ai_support.schemas import (
    ObservedElementPayload,
    PrefilledGrievanceDraft,
    SafePageObservationPayload,
)
from app.features.ai_support.session_manager import (
    InMemorySupportSessionRepository,
    SupportSessionManager,
)
from app.features.ai_support.speech import (
    AiSpeechSettings,
    ElevenLabsSpeechProvider,
    FakeSpeechProvider,
    UnconfiguredSpeechProvider,
    validate_audio_upload,
)
from app.features.ai_support.telemetry import InMemoryTelemetryEmitter
from app.features.ai_support.tool_registry import SupportToolRegistry


def test_multilingual_detection_and_explicit_switching() -> None:
    assert detect_utterance_language("How do I submit a complaint?") == "en"
    assert detect_utterance_language("मेरी शिकायत दर्ज कैसे करें?") == "hi"
    assert detect_utterance_language("माझ्या तक्रारीची स्थिती कशी पहावी?") == "mr"
    assert detect_utterance_language("Mera pani ka shikayat kaise check kare?") == "hi"
    assert detect_utterance_language("Majhya takrar baddal mahiti ahe ka?") == "mr"
    assert detect_explicit_language_switch("Explain that in Marathi") == "mr"
    assert detect_explicit_language_switch("Hindi me batao") == "hi"


def test_audio_upload_validation() -> None:
    with pytest.raises(SupportRuntimeError):
        validate_audio_upload(b"", "audio/webm")
    with pytest.raises(SupportRuntimeError):
        validate_audio_upload(b"abc", "application/pdf")
    with pytest.raises(SupportRuntimeError):
        validate_audio_upload(b"x" * 2048, "audio/webm", max_audio_bytes=1024)
    validate_audio_upload(b"RIFF....WAVE", "audio/wav")


@pytest.mark.anyio
async def test_elevenlabs_adapter_stt_tts_and_unconfigured_fallback() -> None:
    unconf = UnconfiguredSpeechProvider()
    with pytest.raises(SupportRuntimeError) as exc_u:
        await unconf.transcribe(b"abc", mime_type="audio/webm")
    assert exc_u.value.code == SupportErrorCode.PROVIDER_UNAVAILABLE

    cfg = AiSpeechSettings(
        _env_file=None,
        provider="elevenlabs",
        api_key="el-test-key",
        stt_model_id="scribe_v3",
        tts_model_id="eleven_v3",
        default_voice_id="voice_123",
    )
    adapter = ElevenLabsSpeechProvider(cfg)

    stt_resp = httpx.Response(
        200,
        json={
            "text": "माझ्या तक्रारीची स्थिती सांगा",
            "language_code": "mr",
            "language_probability": 0.92,
        },
    )
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=stt_resp)):
        stt = await adapter.transcribe(b"WEBM_BYTES", mime_type="audio/webm")
        assert stt.detected_language == "mr"
        assert stt.needs_confirmation is False

    # Multi-word coherent transcript with moderate language_probability proceeds directly
    stt_low_lang_prob = httpx.Response(
        200,
        json={
            "text": "Can you guide me how I can download my grievance report?",
            "language_code": "en",
            "language_probability": 0.42,
        },
    )
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=stt_low_lang_prob)):
        stt2 = await adapter.transcribe(b"WEBM_BYTES", mime_type="audio/webm")
        assert stt2.needs_confirmation is False

    # Single-word uncertain clip still asks for confirmation
    stt_single_uncertain = httpx.Response(
        200,
        json={
            "text": "hello?",
            "language_code": "en",
            "language_probability": 0.35,
        },
    )
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=stt_single_uncertain)):
        stt3 = await adapter.transcribe(b"WEBM_BYTES", mime_type="audio/webm")
        assert stt3.needs_confirmation is True

    tts_resp = httpx.Response(200, content=b"ID3_AUDIO_DATA")
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=tts_resp)):
        tts = await adapter.synthesize("नमस्कार", language="mr")
        assert tts.audio_bytes == b"ID3_AUDIO_DATA"
        assert tts.content_type == "audio/mpeg"


def _build_voice_app(speech_provider) -> TestClient:
    app = FastAPI()
    app.include_router(ai_support_router, prefix="/api/v1")
    settings = AiSupportSettings(_env_file=None, provider="fake", model="fake-eval")
    repo = InMemorySupportSessionRepository()
    sessions = SupportSessionManager(repo, settings)
    telemetry = InMemoryTelemetryEmitter()
    orch = CitizenSupportOrchestrator(
        settings=settings,
        session_manager=sessions,
        memory_manager=BoundedMemoryManager(),
        provider=FakeSupportProvider(),
        tool_registry=SupportToolRegistry(),
        telemetry=telemetry,
        rate_limiter=SupportRateLimiter(max_requests=20, window_seconds=60),
    )
    app.dependency_overrides[get_optional_citizen] = lambda: None
    app.dependency_overrides[get_support_session_manager] = lambda: sessions
    app.dependency_overrides[get_support_telemetry] = lambda: telemetry
    app.dependency_overrides[get_support_orchestrator] = lambda: orch
    app.dependency_overrides[get_support_speech_provider] = lambda: speech_provider
    return TestClient(app)


def test_push_to_talk_voice_turn_uncertain_confirmation_and_text_fallback() -> None:
    # 1. Uncertain STT prompts user to confirm transcript
    uncertain_client = _build_voice_app(
        FakeSpeechProvider(transcript="submit grievance?", confidence=0.4)
    )
    sess = uncertain_client.post("/api/v1/ai/support/sessions", json={}).json()
    hdrs = {"X-Support-Session-Token": sess["anonymous_session_token"]}

    res_uncertain = uncertain_client.post(
        f"/api/v1/ai/support/sessions/{sess['session_id']}/voice/turn",
        files={"audio": ("rec.webm", b"WEBM_AUDIO", "audio/webm")},
        headers=hdrs,
    )
    assert res_uncertain.status_code == 200
    assert res_uncertain.json()["needs_confirmation"] is True

    # User confirms corrected transcript -> proceeds to orchestrator + TTS
    res_confirmed = uncertain_client.post(
        f"/api/v1/ai/support/sessions/{sess['session_id']}/voice/turn",
        data={"confirmed_transcript": "How do I submit a grievance?"},
        headers=hdrs,
    )
    assert res_confirmed.status_code == 200
    assert res_confirmed.json()["tts_status"] == "synthesized"
    assert res_confirmed.json()["audio_base64"] is not None

    # 2. Unconfigured speech provider leaves text conversation completely usable
    unconf_client = _build_voice_app(UnconfiguredSpeechProvider())
    s2 = unconf_client.post("/api/v1/ai/support/sessions", json={}).json()
    h2 = {"X-Support-Session-Token": s2["anonymous_session_token"]}
    tr_res = unconf_client.post(
        f"/api/v1/ai/support/sessions/{s2['session_id']}/voice/transcribe",
        files={"audio": ("rec.webm", b"WEBM_AUDIO", "audio/webm")},
        headers=h2,
    )
    assert tr_res.status_code == 200
    assert tr_res.json()["speech_status"] == "pending_activation"

    txt_res = unconf_client.post(
        f"/api/v1/ai/support/sessions/{s2['session_id']}/messages",
        json={"content": "How do I submit a grievance?"},
        headers=h2,
    )
    assert txt_res.status_code == 200


def test_voice_turn_grievance_drafting_runs_qa_without_ui_spotlight_collision() -> None:
    app = FastAPI()
    app.include_router(ai_support_router, prefix="/api/v1")
    settings = AiSupportSettings(_env_file=None, provider="fake", model="fake-voice-draft")
    repo = InMemorySupportSessionRepository()
    sessions = SupportSessionManager(repo, settings)
    telemetry = InMemoryTelemetryEmitter()

    def _voice_draft_responder(req):
        if "live gps" in req.user_message.lower() or "10 days" in req.user_message.lower():
            return SupportLLMResponse(
                intent="support.submission_guidance",
                confidence_band="high",
                clarification_needed=False,
                reply="All set. I have prepared your complete grievance draft.",
                language="en",
                draft_stage="ready_to_prefill",
                client_action="prefill_grievance_form",
                grievance_draft=PrefilledGrievanceDraft(
                    title="Limited municipal water supply for 10 days",
                    description="Citizen reports 10 days of severe low-pressure water supply.",
                    category_hint="Water Supply",
                    category_name="Water Supply",
                    department_name="Water Supply Department",
                    taluka_name="Nanded",
                    locality="Vazirabad, Nanded",
                    ready_to_prefill=True,
                ),
            )
        return SupportLLMResponse(
            intent="support.submission_guidance",
            confidence_band="high",
            clarification_needed=True,
            reply=(
                "To draft this accurately: (1) Since when is water limited? "
                "(2) Should I use your live location, or which street/Taluka is this?"
            ),
            language="en",
            draft_stage="gathering_info",
            missing_fields=["duration", "taluka", "locality", "gps_consent"],
            known_facts={"issue": "Limited water supply"},
        )

    orch = CitizenSupportOrchestrator(
        settings=settings,
        session_manager=sessions,
        memory_manager=BoundedMemoryManager(),
        provider=FakeSupportProvider(_voice_draft_responder),
        tool_registry=SupportToolRegistry(),
        telemetry=telemetry,
        rate_limiter=SupportRateLimiter(max_requests=20, window_seconds=60),
    )
    app.dependency_overrides[get_optional_citizen] = lambda: None
    app.dependency_overrides[get_support_session_manager] = lambda: sessions
    app.dependency_overrides[get_support_telemetry] = lambda: telemetry
    app.dependency_overrides[get_support_orchestrator] = lambda: orch
    app.dependency_overrides[get_support_speech_provider] = lambda: FakeSpeechProvider(
        transcript="Can you help me drafting a grievance since my house has limited water supply?"
    )

    client = TestClient(app)
    sess = client.post("/api/v1/ai/support/sessions", json={}).json()
    sid = sess["session_id"]
    hdrs = {"X-Support-Session-Token": sess["anonymous_session_token"]}

    obs = SafePageObservationPayload(
        route="/portal",
        elements=[
            ObservedElementPayload(
                element_id="citizen.nav.new_grievance",
                label="Submit Grievance",
                element_type="link",
            )
        ],
    ).model_dump_json()

    r1 = client.post(
        f"/api/v1/ai/support/sessions/{sid}/voice/turn",
        files={"audio": ("v1.wav", b"RIFFFAKEWAVDATA", "audio/wav")},
        data={"page_observation_json": obs},
        headers=hdrs,
    )
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["dynamic_guide_action"] is None
    assert b1["draft_state"]["active"] is True
    assert b1["draft_state"]["stage"] == "gathering_info"
    assert b1["grievance_draft"] is None

    r2 = client.post(
        f"/api/v1/ai/support/sessions/{sid}/voice/turn",
        data={
            "confirmed_transcript": "Since 10 days, use my live GPS location",
            "page_observation_json": obs,
            "client_context_json": '{"saved_taluka_name": "Nanded", "gps_available": true}',
        },
        headers=hdrs,
    )
    assert r2.status_code == 200
    b2 = r2.json()
    assert b2["dynamic_guide_action"] is None
    assert b2["client_action"] == "prefill_grievance_form"
    assert b2["grievance_draft"]["ready_to_prefill"] is True
    assert b2["grievance_draft"]["taluka_name"] == "Nanded"


def test_clean_stt_transcript_ignores_non_speech_noise_and_pins_consistent_voice() -> None:
    from app.features.ai_support.speech import _clean_stt_transcript

    assert _clean_stt_transcript("[laughs]") == ""
    assert _clean_stt_transcript("[संगीत की आवाज़]") == ""
    assert _clean_stt_transcript("  (sighs)  ") == ""
    assert _clean_stt_transcript("[laughs] My water supply stopped") == "My water supply stopped"

    cfg = AiSpeechSettings(
        _env_file=None,
        provider="elevenlabs",
        api_key="test-key",
        default_voice_id="custom-voice-1",
    )
    tts_provider = ElevenLabsSpeechProvider(cfg)
    assert tts_provider._pinned_voice is None
    tts_provider._pinned_voice = ("EXAVITQu4vr4xnSDxMaL", "eleven_multilingual_v2")
    assert tts_provider._pinned_voice == ("EXAVITQu4vr4xnSDxMaL", "eleven_multilingual_v2")
