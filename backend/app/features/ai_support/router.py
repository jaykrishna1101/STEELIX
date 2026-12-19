"""FastAPI router for Citizen Support AI sessions, messages, and feedback (A01)."""

from __future__ import annotations

import uuid

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Response,
    UploadFile,
    status,
)

from app.core.auth import AuthenticatedCitizen
from app.features.ai_support.attachment_intelligence import (
    MAX_ATTACHMENT_FILES_PER_TURN,
    MAX_ATTACHMENT_SIZE_BYTES,
    RawAttachmentUpload,
)
from app.features.ai_support.dependencies import (
    get_handoff_service,
    get_optional_citizen,
    get_support_orchestrator,
    get_support_provider,
    get_support_session_manager,
    get_support_session_repository,
    get_support_speech_provider,
    get_support_telemetry,
    require_support_representative,
)
from app.features.ai_support.errors import (
    SupportErrorCode,
    SupportRuntimeError,
    build_safe_error_envelope,
)
from app.features.ai_support.handoff import (
    CreateCallbackRequest,
    CreateHandoffRequest,
    HandoffTicketResponse,
    SupportHandoffService,
    UpdateTicketStatusRequest,
)
from app.features.ai_support.langgraph_agent import GuidanceLoopLangGraphRunner
from app.features.ai_support.metrics import (
    SupportMetricsSummary,
    TourTelemetryRequest,
    compute_support_metrics,
)
from app.features.ai_support.orchestrator import CitizenSupportOrchestrator
from app.features.ai_support.postgres_sessions import PostgresSupportSessionRepository
from app.features.ai_support.provider import SupportLLMProvider
from app.features.ai_support.schemas import (
    ClientSupportContext,
    CreateSupportSessionRequest,
    GuidanceControlRequest,
    GuidanceObserveRequest,
    GuidanceObserveResponse,
    GuidanceSessionState,
    PageContext,
    SafePageObservationPayload,
    SendSupportMessageRequest,
    SupportFeedbackRequest,
    SupportFeedbackResponse,
    SupportMessageResponse,
    SupportSessionResponse,
)
from app.features.ai_support.session_manager import SupportSessionManager
from app.features.ai_support.speech import (
    SupportSpeechProvider,
    VoiceTranscriptionResponse,
    VoiceTurnResponse,
    encode_audio_base64,
    get_ai_speech_settings,
)
from app.features.ai_support.telemetry import InMemoryTelemetryEmitter

router = APIRouter(prefix="/ai/support", tags=["ai-support"])


@router.get("/health", summary="Safe non-secret Citizen Support AI health diagnostics")
def get_support_health(
    provider=Depends(get_support_provider),
    repo=Depends(get_support_session_repository),
) -> dict[str, object]:
    speech_cfg = get_ai_speech_settings()
    provider_health = (
        provider.health_snapshot()
        if hasattr(provider, "health_snapshot")
        else {"provider": type(provider).__name__}
    )
    return {
        "status": "ok",
        "persistence_backend": (
            "postgres"
            if isinstance(repo, PostgresSupportSessionRepository)
            else "degraded_in_memory_dev_only"
        ),
        "provider_health": provider_health,
        "speech_status": "ready" if speech_cfg.is_live_ready else "pending_activation",
    }


def _raise_http_for_runtime_error(exc: SupportRuntimeError, trace_id: str) -> HTTPException:
    envelope = build_safe_error_envelope(
        exc.code,
        trace_id=trace_id,
        locale=exc.locale,
        retryable=exc.retryable,
        user_message=exc.user_message,
    )
    return HTTPException(status_code=exc.http_status, detail=envelope.model_dump(mode="json"))


@router.post(
    "/sessions",
    response_model=SupportSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an authenticated or anonymous citizen support session",
)
def create_support_session(
    payload: CreateSupportSessionRequest,
    citizen: AuthenticatedCitizen | None = Depends(get_optional_citizen),
    sessions: SupportSessionManager = Depends(get_support_session_manager),
    telemetry: InMemoryTelemetryEmitter = Depends(get_support_telemetry),
) -> SupportSessionResponse:
    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    created = sessions.create_session(payload, citizen=citizen)
    telemetry.emit(
        "support.session.started",
        outcome="success",
        trace_id=trace_id,
        safe_dimensions={
            "owner_type": created.owner_type,
            "locale": created.preferred_language,
        },
    )
    return created


@router.get(
    "/sessions/{session_id}",
    response_model=SupportSessionResponse,
    summary="Resume an owned active support session",
)
def get_support_session(
    session_id: uuid.UUID,
    citizen: AuthenticatedCitizen | None = Depends(get_optional_citizen),
    x_support_session_token: str | None = Header(default=None),
    sessions: SupportSessionManager = Depends(get_support_session_manager),
) -> SupportSessionResponse:
    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    try:
        rec = sessions.load_owned_session(
            session_id,
            citizen=citizen,
            anon_token=x_support_session_token,
        )
    except SupportRuntimeError as exc:
        raise _raise_http_for_runtime_error(exc, trace_id) from exc

    return SupportSessionResponse(
        session_id=rec.session_id,
        owner_type=rec.owner_type,
        status=rec.status,
        preferred_language=rec.preferred_language,
        expires_at=rec.expires_at,
        messages=rec.messages,
        conversation_state=rec.conversation_state,
    )


@router.post(
    "/sessions/{session_id}/messages",
    response_model=SupportMessageResponse,
    summary="Send a citizen support message through the A01 orchestrator",
)
async def send_support_message(
    session_id: uuid.UUID,
    payload: SendSupportMessageRequest,
    citizen: AuthenticatedCitizen | None = Depends(get_optional_citizen),
    x_support_session_token: str | None = Header(default=None),
    orchestrator: CitizenSupportOrchestrator = Depends(get_support_orchestrator),
) -> SupportMessageResponse:
    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    try:
        return await orchestrator.handle_message(
            session_id,
            payload,
            citizen=citizen,
            anon_token=x_support_session_token,
        )
    except SupportRuntimeError as exc:
        raise _raise_http_for_runtime_error(exc, trace_id) from exc


def _parse_optional_json_model(raw: str | None, model_cls: type[object], field_name: str) -> object:
    if not raw or not raw.strip():
        return None
    try:
        return model_cls.model_validate_json(raw)  # type: ignore[attr-defined]
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid JSON payload for '{field_name}'.",
        ) from exc


@router.post(
    "/sessions/{session_id}/messages/with-attachments",
    response_model=SupportMessageResponse,
    summary="Send a citizen support message with image or PDF attachments",
)
async def send_support_message_with_attachments(
    session_id: uuid.UUID,
    files: list[UploadFile] = File(...),
    content: str = Form(default=""),
    language_hint: str | None = Form(default=None),
    page_context_json: str | None = Form(default=None),
    page_observation_json: str | None = Form(default=None),
    client_context_json: str | None = Form(default=None),
    citizen: AuthenticatedCitizen | None = Depends(get_optional_citizen),
    x_support_session_token: str | None = Header(default=None),
    orchestrator: CitizenSupportOrchestrator = Depends(get_support_orchestrator),
) -> SupportMessageResponse:
    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    if not files:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Please attach at least one file.",
        )

    lang_clean = language_hint.strip().lower() if language_hint else None
    resolved_lang = lang_clean if lang_clean in {"en", "hi", "mr"} else None
    page_context = _parse_optional_json_model(page_context_json, PageContext, "page_context_json")
    page_obs = _parse_optional_json_model(
        page_observation_json, SafePageObservationPayload, "page_observation_json"
    )
    client_ctx = _parse_optional_json_model(
        client_context_json, ClientSupportContext, "client_context_json"
    )
    message_text = content.strip() or "Please inspect the attached file(s) and help me accordingly."
    try:
        payload = SendSupportMessageRequest(
            content=message_text[:4000],
            language_hint=resolved_lang,  # type: ignore[arg-type]
            page_context=page_context,  # type: ignore[arg-type]
            page_observation=page_obs,  # type: ignore[arg-type]
            client_context=client_ctx,  # type: ignore[arg-type]
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid support message payload: {exc}",
        ) from exc

    raw_uploads: list[RawAttachmentUpload] = []
    max_cap = MAX_ATTACHMENT_FILES_PER_TURN + 3
    max_read_cap = MAX_ATTACHMENT_SIZE_BYTES + 1024
    for idx, upload in enumerate(files[:max_cap]):
        data = await upload.read(max_read_cap)
        raw_uploads.append(
            RawAttachmentUpload(
                filename=upload.filename or f"attachment_{idx + 1}",
                content_type=upload.content_type,
                data=data,
            )
        )

    try:
        return await orchestrator.handle_message(
            session_id,
            payload,
            citizen=citizen,
            anon_token=x_support_session_token,
            raw_attachments=raw_uploads,
        )
    except SupportRuntimeError as exc:
        raise _raise_http_for_runtime_error(exc, trace_id) from exc


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Close an owned support session",
)
def close_support_session(
    session_id: uuid.UUID,
    citizen: AuthenticatedCitizen | None = Depends(get_optional_citizen),
    x_support_session_token: str | None = Header(default=None),
    sessions: SupportSessionManager = Depends(get_support_session_manager),
) -> Response:
    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    try:
        sessions.close_session(
            session_id,
            citizen=citizen,
            anon_token=x_support_session_token,
        )
    except SupportRuntimeError as exc:
        raise _raise_http_for_runtime_error(exc, trace_id) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/feedback",
    response_model=SupportFeedbackResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit citizen support helpfulness feedback (A09 foundation)",
)
def submit_support_feedback(
    payload: SupportFeedbackRequest,
    citizen: AuthenticatedCitizen | None = Depends(get_optional_citizen),
    x_support_session_token: str | None = Header(default=None),
    sessions: SupportSessionManager = Depends(get_support_session_manager),
    telemetry: InMemoryTelemetryEmitter = Depends(get_support_telemetry),
) -> SupportFeedbackResponse:
    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    try:
        sessions.load_owned_session(
            payload.session_id,
            citizen=citizen,
            anon_token=x_support_session_token,
        )
    except SupportRuntimeError as exc:
        raise _raise_http_for_runtime_error(exc, trace_id) from exc

    event = telemetry.emit(
        "support.feedback.submitted",
        outcome="success",
        trace_id=trace_id,
        safe_dimensions={
            "helpful": payload.helpful,
            "reason_code": payload.reason_code,
        },
    )
    return SupportFeedbackResponse(recorded=True, event_id=event.event_id, trace_id=trace_id)


@router.post(
    "/sessions/{session_id}/voice/transcribe",
    response_model=VoiceTranscriptionResponse,
    summary="Transcribe push-to-talk citizen audio via ElevenLabs STT (A04)",
)
async def transcribe_support_voice(
    session_id: uuid.UUID,
    audio: UploadFile = File(...),
    citizen: AuthenticatedCitizen | None = Depends(get_optional_citizen),
    x_support_session_token: str | None = Header(default=None),
    sessions: SupportSessionManager = Depends(get_support_session_manager),
    speech: SupportSpeechProvider = Depends(get_support_speech_provider),
) -> VoiceTranscriptionResponse:
    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    try:
        rec = sessions.load_owned_session(
            session_id,
            citizen=citizen,
            anon_token=x_support_session_token,
        )
        raw_bytes = await audio.read()
        result = await speech.transcribe(
            raw_bytes,
            mime_type=audio.content_type or "audio/webm",
            preferred_language=rec.preferred_language,
        )
        return VoiceTranscriptionResponse(
            transcript=result.transcript,
            detected_language=result.detected_language,
            confidence=result.confidence,
            needs_confirmation=result.needs_confirmation,
            speech_status="transcribed",
        )
    except SupportRuntimeError as exc:
        if exc.code == SupportErrorCode.PROVIDER_UNAVAILABLE:
            return VoiceTranscriptionResponse(
                transcript="",
                detected_language="en",
                confidence=0.0,
                needs_confirmation=True,
                speech_status="pending_activation",
            )
        raise _raise_http_for_runtime_error(exc, trace_id) from exc


@router.post(
    "/sessions/{session_id}/voice/turn",
    response_model=VoiceTurnResponse,
    summary="Push-to-talk voice conversation turn (STT -> Orchestrator -> TTS) (A04)",
)
async def submit_support_voice_turn(
    session_id: uuid.UUID,
    audio: UploadFile | None = File(default=None),
    confirmed_transcript: str | None = Form(default=None),
    page_observation_json: str | None = Form(default=None),
    client_context_json: str | None = Form(default=None),
    citizen: AuthenticatedCitizen | None = Depends(get_optional_citizen),
    x_support_session_token: str | None = Header(default=None),
    sessions: SupportSessionManager = Depends(get_support_session_manager),
    orchestrator: CitizenSupportOrchestrator = Depends(get_support_orchestrator),
    speech: SupportSpeechProvider = Depends(get_support_speech_provider),
) -> VoiceTurnResponse:
    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    try:
        rec = sessions.load_owned_session(
            session_id,
            citizen=citizen,
            anon_token=x_support_session_token,
        )
    except SupportRuntimeError as exc:
        raise _raise_http_for_runtime_error(exc, trace_id) from exc

    transcript_text = (confirmed_transcript or "").strip()
    detected_lang = rec.preferred_language
    needs_confirm = False

    if not transcript_text:
        if audio is None:
            raise _raise_http_for_runtime_error(
                SupportRuntimeError(
                    SupportErrorCode.TOOL_VALIDATION_FAILED,
                    "Either audio or confirmed_transcript is required.",
                    locale=rec.preferred_language,
                ),
                trace_id,
            )
        raw_bytes = await audio.read()
        try:
            stt = await speech.transcribe(
                raw_bytes,
                mime_type=audio.content_type or "audio/webm",
                preferred_language=rec.preferred_language,
            )
            transcript_text = stt.transcript
            detected_lang = stt.detected_language
            needs_confirm = stt.needs_confirmation
        except SupportRuntimeError as exc:
            raise _raise_http_for_runtime_error(exc, trace_id) from exc

    if not transcript_text:
        return VoiceTurnResponse(
            transcript="",
            detected_language=detected_lang,
            needs_confirmation=False,
            assistant_reply="",
            intent="support.voice_help",
            tts_status="skipped_privacy",
        )

    if needs_confirm:
        return VoiceTurnResponse(
            transcript=transcript_text,
            detected_language=detected_lang,
            needs_confirmation=True,
            assistant_reply=(
                "Speech recognition was uncertain. Please review or edit your transcript "
                "before sending."
            ),
            intent="support.voice_help",
            tts_status="pending_activation",
        )

    parsed_obs: SafePageObservationPayload | None = None
    if page_observation_json:
        try:
            parsed_obs = SafePageObservationPayload.model_validate_json(page_observation_json)
        except Exception:
            parsed_obs = None

    parsed_client_ctx: ClientSupportContext | None = None
    if client_context_json:
        try:
            parsed_client_ctx = ClientSupportContext.model_validate_json(client_context_json)
        except Exception:
            parsed_client_ctx = None

    msg_resp = await orchestrator.handle_message(
        session_id=session_id,
        payload=SendSupportMessageRequest(
            content=transcript_text,
            language_hint=detected_lang,
            page_observation=parsed_obs,
            client_context=parsed_client_ctx,
        ),
        citizen=citizen,
        anon_token=x_support_session_token,
    )

    speech_cfg = get_ai_speech_settings()
    if (
        msg_resp.intent == "support.personal_grievance_status"
        and not speech_cfg.allow_personal_audio_to_cloud_speech
    ):
        return VoiceTurnResponse(
            transcript=transcript_text,
            detected_language=msg_resp.language,
            needs_confirmation=False,
            assistant_reply=msg_resp.reply,
            intent=msg_resp.intent,
            tts_status="skipped_privacy",
            suggested_actions=msg_resp.suggested_actions,
            dynamic_guide_action=msg_resp.dynamic_guide_action,
            guidance_state=msg_resp.guidance_state,
            grievance_draft=msg_resp.grievance_draft,
            draft_state=msg_resp.draft_state,
            client_action=msg_resp.client_action,
        )

    try:
        tts = await speech.synthesize(msg_resp.reply, language=msg_resp.language)
        return VoiceTurnResponse(
            transcript=transcript_text,
            detected_language=msg_resp.language,
            needs_confirmation=False,
            assistant_reply=msg_resp.reply,
            intent=msg_resp.intent,
            audio_base64=encode_audio_base64(tts.audio_bytes),
            audio_content_type=tts.content_type,
            tts_status="synthesized",
            suggested_actions=msg_resp.suggested_actions,
            dynamic_guide_action=msg_resp.dynamic_guide_action,
            guidance_state=msg_resp.guidance_state,
            grievance_draft=msg_resp.grievance_draft,
            draft_state=msg_resp.draft_state,
            client_action=msg_resp.client_action,
        )
    except SupportRuntimeError as exc:
        tts_stat = (
            "pending_activation" if exc.code == SupportErrorCode.PROVIDER_UNAVAILABLE else "failed"
        )
        return VoiceTurnResponse(
            transcript=transcript_text,
            detected_language=msg_resp.language,
            needs_confirmation=False,
            assistant_reply=msg_resp.reply,
            intent=msg_resp.intent,
            tts_status=tts_stat,
            suggested_actions=msg_resp.suggested_actions,
            dynamic_guide_action=msg_resp.dynamic_guide_action,
            guidance_state=msg_resp.guidance_state,
            grievance_draft=msg_resp.grievance_draft,
            draft_state=msg_resp.draft_state,
            client_action=msg_resp.client_action,
        )


@router.post(
    "/handoff",
    response_model=HandoffTicketResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Request human support handoff with explicit citizen consent (A06)",
)
def create_human_handoff(
    payload: CreateHandoffRequest,
    citizen: AuthenticatedCitizen | None = Depends(get_optional_citizen),
    x_support_session_token: str | None = Header(default=None),
    handoff: SupportHandoffService = Depends(get_handoff_service),
) -> HandoffTicketResponse:
    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    try:
        return handoff.request_handoff(
            session_id=payload.session_id,
            consent_to_share_summary=payload.consent_to_share_summary,
            summary=payload.summary,
            preferred_language=payload.preferred_language,
            idempotency_key=payload.idempotency_key,
            citizen=citizen,
            anon_token=x_support_session_token,
            trace_id=trace_id,
        )
    except SupportRuntimeError as exc:
        raise _raise_http_for_runtime_error(exc, trace_id) from exc


@router.post(
    "/callback",
    response_model=HandoffTicketResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Request support callback with explicit consent (A06)",
)
def create_callback_request(
    payload: CreateCallbackRequest,
    citizen: AuthenticatedCitizen | None = Depends(get_optional_citizen),
    x_support_session_token: str | None = Header(default=None),
    handoff: SupportHandoffService = Depends(get_handoff_service),
) -> HandoffTicketResponse:
    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    try:
        return handoff.request_callback(
            session_id=payload.session_id,
            consent_to_share_summary=payload.consent_to_share_summary,
            contact_phone_or_hint=payload.contact_phone_or_hint,
            preferred_time_window=payload.preferred_time_window,
            preferred_language=payload.preferred_language,
            topic_summary=payload.topic_summary,
            idempotency_key=payload.idempotency_key,
            citizen=citizen,
            anon_token=x_support_session_token,
            trace_id=trace_id,
        )
    except SupportRuntimeError as exc:
        raise _raise_http_for_runtime_error(exc, trace_id) from exc


@router.get(
    "/handoff/{ticket_id}",
    response_model=HandoffTicketResponse,
    summary="Get citizen-owned handoff/callback ticket status (A06)",
)
def get_handoff_ticket(
    ticket_id: uuid.UUID,
    citizen: AuthenticatedCitizen | None = Depends(get_optional_citizen),
    x_support_session_token: str | None = Header(default=None),
    handoff: SupportHandoffService = Depends(get_handoff_service),
) -> HandoffTicketResponse:
    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    try:
        return handoff.get_ticket(ticket_id, citizen=citizen, anon_token=x_support_session_token)
    except SupportRuntimeError as exc:
        raise _raise_http_for_runtime_error(exc, trace_id) from exc


@router.post(
    "/handoff/{ticket_id}/cancel",
    response_model=HandoffTicketResponse,
    summary="Cancel citizen-owned handoff/callback request (A06)",
)
def cancel_handoff_ticket(
    ticket_id: uuid.UUID,
    citizen: AuthenticatedCitizen | None = Depends(get_optional_citizen),
    x_support_session_token: str | None = Header(default=None),
    handoff: SupportHandoffService = Depends(get_handoff_service),
) -> HandoffTicketResponse:
    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    try:
        return handoff.cancel_ticket(
            ticket_id,
            citizen=citizen,
            anon_token=x_support_session_token,
            trace_id=trace_id,
        )
    except SupportRuntimeError as exc:
        raise _raise_http_for_runtime_error(exc, trace_id) from exc


@router.get(
    "/handoff/session/{session_id}",
    response_model=list[HandoffTicketResponse],
    summary="List handoff/callback tickets for an owned support session (A06)",
)
def list_session_handoff_tickets(
    session_id: uuid.UUID,
    citizen: AuthenticatedCitizen | None = Depends(get_optional_citizen),
    x_support_session_token: str | None = Header(default=None),
    handoff: SupportHandoffService = Depends(get_handoff_service),
) -> list[HandoffTicketResponse]:
    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    try:
        return handoff.list_session_tickets(
            session_id,
            citizen=citizen,
            anon_token=x_support_session_token,
        )
    except SupportRuntimeError as exc:
        raise _raise_http_for_runtime_error(exc, trace_id) from exc


@router.get(
    "/rep/queue",
    response_model=list[HandoffTicketResponse],
    summary="Authorised support-representative queue view (A06)",
)
def list_support_rep_queue(
    _rep: AuthenticatedCitizen = Depends(require_support_representative),
    handoff: SupportHandoffService = Depends(get_handoff_service),
) -> list[HandoffTicketResponse]:
    return handoff.list_rep_queue()


@router.patch(
    "/rep/tickets/{ticket_id}",
    response_model=HandoffTicketResponse,
    summary="Update support ticket status by authorised representative (A06)",
)
def update_support_rep_ticket(
    ticket_id: uuid.UUID,
    payload: UpdateTicketStatusRequest,
    rep: AuthenticatedCitizen = Depends(require_support_representative),
    handoff: SupportHandoffService = Depends(get_handoff_service),
) -> HandoffTicketResponse:
    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    try:
        return handoff.rep_update_status(
            ticket_id,
            status=payload.status,
            rep_user_id=rep.user_id,
            trace_id=trace_id,
        )
    except SupportRuntimeError as exc:
        raise _raise_http_for_runtime_error(exc, trace_id) from exc


@router.get(
    "/metrics",
    response_model=SupportMetricsSummary,
    summary="Authorised citizen_support aggregate metrics (A09)",
)
def get_support_metrics(
    _rep: AuthenticatedCitizen = Depends(require_support_representative),
    telemetry: InMemoryTelemetryEmitter = Depends(get_support_telemetry),
) -> SupportMetricsSummary:
    return compute_support_metrics(telemetry.events)


@router.post(
    "/tours/events",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Record privacy-safe interactive tour telemetry (A08/A09)",
)
def record_tour_event(
    payload: TourTelemetryRequest,
    telemetry: InMemoryTelemetryEmitter = Depends(get_support_telemetry),
) -> dict[str, bool]:
    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    telemetry.emit(
        "support.tour.event",
        outcome="failed" if payload.event == "failed" else "success",
        trace_id=trace_id,
        safe_dimensions={"event": payload.event, "tour_id": payload.tour_id},
    )
    return {"recorded": True}


_GUIDANCE_RUNNERS: dict[tuple[int, int], GuidanceLoopLangGraphRunner] = {}


def _get_guidance_runner(
    sessions: SupportSessionManager,
    provider: SupportLLMProvider,
) -> GuidanceLoopLangGraphRunner:
    key = (id(sessions), id(provider))
    runner = _GUIDANCE_RUNNERS.get(key)
    if runner is None:
        if len(_GUIDANCE_RUNNERS) > 32:
            _GUIDANCE_RUNNERS.clear()
        runner = GuidanceLoopLangGraphRunner(session_manager=sessions, provider=provider)
        _GUIDANCE_RUNNERS[key] = runner
    return runner


@router.post(
    "/sessions/{session_id}/guidance/observe",
    response_model=GuidanceObserveResponse,
    summary="Verify live page outcome and advance or replan dynamic guidance via LangGraph (A08)",
)
async def observe_guidance_progress(
    session_id: uuid.UUID,
    payload: GuidanceObserveRequest,
    citizen: AuthenticatedCitizen | None = Depends(get_optional_citizen),
    x_support_session_token: str | None = Header(default=None),
    sessions: SupportSessionManager = Depends(get_support_session_manager),
    provider: SupportLLMProvider = Depends(get_support_provider),
) -> GuidanceObserveResponse:
    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    try:
        rec = sessions.load_owned_session(
            session_id,
            citizen=citizen,
            anon_token=x_support_session_token,
        )
    except SupportRuntimeError as exc:
        raise _raise_http_for_runtime_error(exc, trace_id) from exc

    runner = _get_guidance_runner(sessions, provider)
    return await runner.observe(
        session=rec,
        observation=payload.page_observation,
        user_action_hint=payload.user_action_hint,
    )


@router.post(
    "/sessions/{session_id}/guidance/control",
    response_model=GuidanceSessionState,
    summary="Pause, resume, clear, or cancel active dynamic guidance (A08)",
)
def control_guidance_session(
    session_id: uuid.UUID,
    payload: GuidanceControlRequest,
    citizen: AuthenticatedCitizen | None = Depends(get_optional_citizen),
    x_support_session_token: str | None = Header(default=None),
    sessions: SupportSessionManager = Depends(get_support_session_manager),
) -> GuidanceSessionState:
    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    try:
        rec = sessions.load_owned_session(
            session_id,
            citizen=citizen,
            anon_token=x_support_session_token,
        )
    except SupportRuntimeError as exc:
        raise _raise_http_for_runtime_error(exc, trace_id) from exc

    cur = rec.conversation_state.guidance_state
    status_map = {
        "pause": "PAUSED",
        "resume": "GUIDING",
        "cancel": "CANCELLED",
        "clear": "IDLE",
    }
    next_state = cur.model_copy(
        update={
            "status": status_map[payload.action],
            "highlighted_target": None
            if payload.action in {"cancel", "clear"}
            else cur.highlighted_target,
        }
    )
    updated_conv = rec.conversation_state.model_copy(update={"guidance_state": next_state})
    sessions.append_turn_messages(
        rec,
        new_messages=[],
        updated_state=updated_conv,
        preferred_language=rec.preferred_language,
    )
    return next_state
