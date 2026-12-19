"""B03: Conversational, Voice & Multilingual Grievance Drafting Service."""

from __future__ import annotations

import hashlib
import threading
import uuid
from typing import Any, Literal

from fastapi import HTTPException, status
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.ai_case.contracts import (
    CaseDomainToolName,
    CaseGrievanceDraftDTO,
    DraftFieldState,
    DraftLocationConfirmation,
    EvidenceAnalysisResult,
    ExplicitSubmissionConfirmation,
    VoiceIntakeTranscript,
)
from app.features.ai_case.provider import CaseProviderError
from app.features.ai_case.runtime import (
    ActorScope,
    CaseExecutionContext,
    CaseIntelligenceOrchestrator,
    CasePromptRegistry,
    RegisteredTool,
)
from app.services.grievance_intake_service import (
    acquire_intake_idempotency_lock,
    create_grievance_record_in_tx,
    load_category_policy,
    lookup_intake_idempotency,
)


class VoiceTranscribeRequest(BaseModel):
    """B-owned voice intake request (independent of Developer A's A04)."""

    language_code: str = Field(default="en", min_length=2, max_length=16)
    audio_filename: str = Field(..., min_length=1, max_length=255)
    mime_type: str = Field(default="audio/webm", max_length=64)
    fallback_transcript_hint: str | None = Field(default=None, max_length=5000)


class PrepareDraftRequest(BaseModel):
    """Citizen conversational input to create or revise an editable grievance draft."""

    draft_id: str | None = Field(default=None, max_length=128)
    session_id: str | None = Field(default=None, max_length=128)
    language_code: str = Field(default="en", min_length=2, max_length=16)
    citizen_message: str = Field(..., min_length=5, max_length=5000)
    location: DraftLocationConfirmation | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    evidence_summaries: list[EvidenceAnalysisResult] = Field(default_factory=list)


class UpdateDraftFieldRequest(BaseModel):
    """Citizen action to accept, edit, or reject an AI-suggested draft field."""

    field_name: Literal[
        "title",
        "description",
        "suggested_category_id",
        "suggested_subcategory",
        "suggested_department_code",
        "suggested_priority",
    ]
    action: DraftFieldState
    new_value: str | None = Field(default=None, max_length=5000)


class DraftSubmitResponse(BaseModel):
    """Result of explicit citizen submission confirmation backed by persistent DB intake."""

    draft_id: str
    grievance_id: uuid.UUID
    grievance_reference: str
    status: Literal["SUBMITTED"] = "SUBMITTED"
    explicit_user_confirmed: Literal[True] = True


_DRAFT_STORE_LOCK = threading.Lock()
_DRAFT_STORE: dict[str, CaseGrievanceDraftDTO] = {}


def _handle_voice_transcribe(
    inp: BaseModel,
    _context: CaseExecutionContext,
    orchestrator: CaseIntelligenceOrchestrator,
) -> VoiceIntakeTranscript:
    req = VoiceTranscribeRequest.model_validate(inp)
    transcript = (
        req.fallback_transcript_hint.strip()
        if req.fallback_transcript_hint and req.fallback_transcript_hint.strip()
        else ""
    )
    if transcript:
        provider_name = orchestrator.settings.speech_provider.strip() or "client_transcript_hint"
        return VoiceIntakeTranscript(
            language_code=req.language_code,
            transcript_text=transcript,
            provider=provider_name,
            confidence=0.82,
        )
    raise CaseProviderError(
        code="PROVIDER_UNCONFIGURED",
        detail=(
            "No live speech-to-text provider is configured and no client transcript was supplied."
        ),
        status_code=503,
        retryable=False,
    )


def _handle_prepare_draft(
    inp: BaseModel,
    context: CaseExecutionContext,
    orchestrator: CaseIntelligenceOrchestrator,
) -> CaseGrievanceDraftDTO:
    req = PrepareDraftRequest.model_validate(inp)
    _, system_prompt = CasePromptRegistry.get("grievance_drafting")

    completion = orchestrator.provider.complete_json(
        system_prompt=system_prompt,
        user_payload={
            "language_code": req.language_code,
            "citizen_message": req.citizen_message,
            "evidence_tags": [
                tag for ev in req.evidence_summaries for tag in ev.issue_characteristics
            ],
        },
    )
    parsed = dict(completion.parsed)
    title_raw = parsed.get("title")
    desc_raw = parsed.get("description")
    if not isinstance(title_raw, str) or not title_raw.strip():
        raise CaseProviderError(
            code="MALFORMED_MODEL_RESPONSE",
            detail="Model draft output did not provide a valid title.",
            status_code=502,
            retryable=False,
        )
    loc = req.location or DraftLocationConfirmation()
    missing_prompts: list[str] = []
    if not loc.address_text and loc.latitude is None:
        missing_prompts.append("Please confirm the street address or map pin for this issue.")
    if not req.evidence_ids:
        missing_prompts.append("Optional: attach a photo or PDF if available.")

    draft_id = req.draft_id or str(uuid.uuid4())
    # Conversational approval like "that looks good" must NEVER auto-submit.
    draft = CaseGrievanceDraftDTO(
        draft_id=draft_id,
        citizen_user_id=context.actor_user_id,
        language_code=req.language_code,
        title=title_raw.strip()[:200],
        description=(
            desc_raw.strip()
            if isinstance(desc_raw, str) and desc_raw.strip()
            else req.citizen_message
        )[:5000],
        suggested_category_id=parsed.get("suggested_category_id"),
        suggested_subcategory=parsed.get("suggested_subcategory"),
        suggested_department_code=parsed.get("suggested_department_code"),
        suggested_priority=parsed.get("suggested_priority", "MEDIUM"),
        location=loc,
        evidence_ids=req.evidence_ids,
        evidence_summaries=req.evidence_summaries,
        missing_info_prompts=missing_prompts,
        field_states={
            "title": DraftFieldState.SUGGESTED,
            "description": DraftFieldState.SUGGESTED,
            "suggested_category_id": DraftFieldState.SUGGESTED,
            "suggested_department_code": DraftFieldState.SUGGESTED,
            "suggested_priority": DraftFieldState.SUGGESTED,
        },
        requires_explicit_submission=True,
        is_submitted=False,
    )

    with _DRAFT_STORE_LOCK:
        _DRAFT_STORE[draft.draft_id] = draft

    if context.session_id:
        orchestrator.memory.append_turn(
            session_id=context.session_id,
            owner_user_id=context.actor_user_id,
            role="assistant_draft",
            content=f"Prepared draft {draft.draft_id}",
        )
    return draft


def ensure_b03_tools_registered(orchestrator: CaseIntelligenceOrchestrator) -> None:
    """Idempotently register B03 voice & drafting tools on the orchestrator."""
    try:
        orchestrator.registry.get(CaseDomainToolName.TRANSCRIBE_INTAKE_VOICE)
    except HTTPException:
        orchestrator.registry.register(
            RegisteredTool(
                name=CaseDomainToolName.TRANSCRIBE_INTAKE_VOICE,
                allowed_scopes=frozenset({ActorScope.CITIZEN}),
                input_schema=VoiceTranscribeRequest,
                output_schema=VoiceIntakeTranscript,
                handler=lambda inp, ctx: _handle_voice_transcribe(inp, ctx, orchestrator),
                description="Transcribe citizen voice intake using B-owned adapter.",
            )
        )

    try:
        orchestrator.registry.get(CaseDomainToolName.PREPARE_GRIEVANCE_DRAFT)
    except HTTPException:
        orchestrator.registry.register(
            RegisteredTool(
                name=CaseDomainToolName.PREPARE_GRIEVANCE_DRAFT,
                allowed_scopes=frozenset({ActorScope.CITIZEN}),
                input_schema=PrepareDraftRequest,
                output_schema=CaseGrievanceDraftDTO,
                handler=lambda inp, ctx: _handle_prepare_draft(inp, ctx, orchestrator),
                description="Prepare editable grievance draft requiring explicit confirmation.",
            )
        )


def transcribe_voice_for_citizen(
    orchestrator: CaseIntelligenceOrchestrator,
    req: VoiceTranscribeRequest,
    context: CaseExecutionContext,
) -> VoiceIntakeTranscript:
    ensure_b03_tools_registered(orchestrator)
    res = orchestrator.invoke_tool(
        CaseDomainToolName.TRANSCRIBE_INTAKE_VOICE,
        req.model_dump(),
        context,
        untrusted_text_fields=("fallback_transcript_hint", "audio_filename"),
    )
    return VoiceIntakeTranscript.model_validate(res)


def prepare_draft_for_citizen(
    orchestrator: CaseIntelligenceOrchestrator,
    req: PrepareDraftRequest,
    context: CaseExecutionContext,
) -> CaseGrievanceDraftDTO:
    ensure_b03_tools_registered(orchestrator)
    res = orchestrator.invoke_tool(
        CaseDomainToolName.PREPARE_GRIEVANCE_DRAFT,
        req.model_dump(),
        context,
        untrusted_text_fields=("citizen_message",),
    )
    return CaseGrievanceDraftDTO.model_validate(res)


def update_draft_field_for_citizen(
    draft_id: str,
    citizen_user_id: str,
    req: UpdateDraftFieldRequest,
) -> CaseGrievanceDraftDTO:
    with _DRAFT_STORE_LOCK:
        draft = _DRAFT_STORE.get(draft_id)
        if draft is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft not found.")
        if draft.citizen_user_id != citizen_user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not own this grievance draft.",
            )
        if draft.is_submitted:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Submitted drafts cannot be edited.",
            )

        updates: dict[str, Any] = {}
        new_states = dict(draft.field_states)
        new_states[req.field_name] = req.action
        updates["field_states"] = new_states

        if req.action == DraftFieldState.REJECTED:
            if req.field_name in {
                "suggested_category_id",
                "suggested_subcategory",
                "suggested_department_code",
            }:
                updates[req.field_name] = None
        elif req.action == DraftFieldState.EDITED and req.new_value is not None:
            updates[req.field_name] = req.new_value

        updated = draft.model_copy(update=updates)
        _DRAFT_STORE[draft_id] = updated
        return updated


def submit_draft_with_explicit_confirmation(
    draft_id: str,
    citizen_user_id: str,
    confirmation: ExplicitSubmissionConfirmation,
    settings: Settings | None = None,
) -> DraftSubmitResponse:
    """Persist an explicitly confirmed AI grievance draft via canonical intake in Postgres."""
    if confirmation.draft_id != draft_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Confirmation draft_id does not match URL draft_id.",
        )

    with _DRAFT_STORE_LOCK:
        draft = _DRAFT_STORE.get(draft_id)
        if draft is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft not found.")
        if draft.citizen_user_id != citizen_user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not own this grievance draft.",
            )
        if draft.is_submitted:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Draft has already been submitted.",
            )

    chosen_cat = (confirmation.category_id or draft.suggested_category_id or "").strip()
    if not chosen_cat:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Please confirm a valid grievance category before submitting.",
        )

    try:
        citizen_uuid = uuid.UUID(citizen_user_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Valid authenticated citizen UUID is required to submit a grievance.",
        ) from exc

    locality = (
        confirmation.locality
        or draft.location.broad_locality
        or draft.location.address_text
        or "Nanded"
    ).strip()[:200]
    if len(locality) < 2:
        locality = "Nanded"

    chosen_incident_date = confirmation.incident_date or draft.incident_date
    chosen_incident_duration = confirmation.incident_duration or draft.incident_duration
    chosen_reference_number = confirmation.reference_number or draft.reference_number
    chosen_desired_outcome = confirmation.desired_outcome or draft.desired_outcome

    draft_idem_key = f"ai-draft:{draft_id}"
    digest_base = f"{draft_id}:{draft.title}:{draft.description}:{locality}"
    if any(
        v is not None
        for v in (
            chosen_incident_date,
            chosen_incident_duration,
            chosen_reference_number,
            chosen_desired_outcome,
        )
    ):
        digest_base = (
            f"{digest_base}:{chosen_incident_date}:{chosen_incident_duration}:"
            f"{chosen_reference_number}:{chosen_desired_outcome}"
        )
    draft_digest = hashlib.sha256(digest_base.encode()).hexdigest()

    with open_rls_transaction(citizen_uuid, settings=settings) as conn:
        acquire_intake_idempotency_lock(
            conn,
            actor_user_id=citizen_uuid,
            idempotency_key=draft_idem_key,
        )
        replay = lookup_intake_idempotency(
            conn,
            actor_user_id=citizen_uuid,
            idempotency_key=draft_idem_key,
            payload_sha256=draft_digest,
        )
        if replay is not None:
            existing_gid, existing_ref = replay
            return DraftSubmitResponse(
                draft_id=draft_id,
                grievance_id=existing_gid,
                grievance_reference=existing_ref,
            )
        profile = conn.execute(
            """
            SELECT display_name, preferred_language
            FROM app.user_profiles
            WHERE id = %s;
            """,
            (citizen_uuid,),
        ).fetchone()
        if profile is None or not (profile[0] and str(profile[0]).strip()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Please complete your citizen profile before raising a grievance.",
            )
        reporter_name = str(profile[0]).strip()
        preferred_language = str(profile[1] or draft.language_code or "en")

        category = load_category_policy(
            conn,
            category_id=chosen_cat,
            subcategory=confirmation.subcategory,
            jurisdiction_id=confirmation.jurisdiction_id,
        )

        jurisdiction_id: uuid.UUID | None = None
        taluka_name = (draft.location.broad_taluka or "").strip()
        if confirmation.jurisdiction_id is not None:
            j_row = conn.execute(
                """
                SELECT id, name
                FROM app.jurisdictions
                WHERE id = %s AND jurisdiction_level = 'TALUKA';
                """,
                (confirmation.jurisdiction_id,),
            ).fetchone()
            if j_row is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Selected taluka is invalid.",
                )
            jurisdiction_id, taluka_name = j_row[0], str(j_row[1])
        else:
            if confirmation.jurisdiction_code and confirmation.jurisdiction_code.strip():
                j_row = conn.execute(
                    """
                    SELECT id, name
                    FROM app.jurisdictions
                    WHERE jurisdiction_code = %s AND jurisdiction_level = 'TALUKA'
                    LIMIT 1;
                    """,
                    (confirmation.jurisdiction_code.strip(),),
                ).fetchone()
                if j_row is not None:
                    jurisdiction_id, taluka_name = j_row[0], str(j_row[1])
            if jurisdiction_id is None and taluka_name:
                j_row = conn.execute(
                    """
                    SELECT id, name
                    FROM app.jurisdictions
                    WHERE jurisdiction_level = 'TALUKA' AND LOWER(name) = LOWER(%s)
                    LIMIT 1;
                    """,
                    (taluka_name,),
                ).fetchone()
                if j_row is not None:
                    jurisdiction_id, taluka_name = j_row[0], str(j_row[1])
            if jurisdiction_id is None:
                j_row = conn.execute(
                    """
                    SELECT j.id, j.name
                    FROM app.department_jurisdictions dj
                    JOIN app.jurisdictions j ON j.id = dj.jurisdiction_id
                    WHERE dj.department_id = %s AND j.jurisdiction_level = 'TALUKA'
                    ORDER BY j.name ASC
                    LIMIT 1;
                    """,
                    (category.department_id,),
                ).fetchone()
                if j_row is not None:
                    jurisdiction_id, taluka_name = j_row[0], str(j_row[1])

        created = create_grievance_record_in_tx(
            conn,
            citizen_user_id=citizen_uuid,
            actor_user_id=citizen_uuid,
            actor_kind="citizen",
            category=category,
            jurisdiction_id=jurisdiction_id,
            taluka_name=taluka_name or "Nanded",
            title=draft.title,
            description=draft.description,
            locality=locality,
            preferred_language=preferred_language,
            reporter_name=reporter_name,
            latitude=draft.location.latitude if draft.location.citizen_confirmed else None,
            longitude=draft.location.longitude if draft.location.citizen_confirmed else None,
            incident_date=chosen_incident_date,
            incident_duration=chosen_incident_duration,
            reference_number=chosen_reference_number,
            desired_outcome=chosen_desired_outcome,
            priority_override=draft.suggested_priority,
            status_reason_code="AI_DRAFT_CONFIRMED_SUBMITTED",
            status_safe_note="Grievance submitted after explicit citizen confirmation of AI draft.",
            audit_action="GRIEVANCE_AI_DRAFT_SUBMITTED",
            audit_extra_metadata={"draft_id": draft_id},
            idempotency_key=draft_idem_key,
            payload_sha256=draft_digest,
        )

    with _DRAFT_STORE_LOCK:
        current = _DRAFT_STORE.get(draft_id)
        if current is not None:
            _DRAFT_STORE[draft_id] = current.model_copy(update={"is_submitted": True})

    return DraftSubmitResponse(
        draft_id=draft_id,
        grievance_id=created.grievance_id,
        grievance_reference=created.tracking_ref,
    )
