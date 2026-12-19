"""B02: AI Evidence Understanding & Multimodal Analysis service."""

from __future__ import annotations

from fastapi import HTTPException, status
from pydantic import BaseModel, Field, ValidationError

from app.features.ai_case.contracts import (
    CaseDomainToolName,
    EvidenceAnalysisResult,
    classify_confidence_band,
)
from app.features.ai_case.guardrails import inspect_untrusted_text
from app.features.ai_case.provider import CaseProviderError
from app.features.ai_case.runtime import (
    ActorScope,
    CaseExecutionContext,
    CaseIntelligenceOrchestrator,
    CasePromptRegistry,
    RegisteredTool,
)
from app.services.evidence_service import extract_pdf_text_excerpt, normalize_image_for_vision

SUPPORTED_EVIDENCE_MIMES: frozenset[str] = frozenset(
    {"image/jpeg", "image/png", "image/webp", "application/pdf"}
)


class EvidenceAnalysisRequest(BaseModel):
    """Input payload for B02 cautious multimodal evidence analysis."""

    evidence_id: str = Field(..., min_length=1, max_length=128)
    mime_type: str = Field(..., min_length=3, max_length=100)
    filename: str | None = Field(default=None, max_length=255)
    file_size_bytes: int | None = Field(default=None, ge=1)
    width_px: int | None = Field(default=None, ge=1)
    height_px: int | None = Field(default=None, ge=1)
    citizen_description: str = Field(default="", max_length=2000)
    extracted_pdf_text: str | None = Field(default=None, max_length=4000)
    inline_images: list[tuple[str, str]] = Field(default_factory=list, exclude=True)


def _handle_analyse_evidence(
    inp: BaseModel,
    context: CaseExecutionContext,
    orchestrator: CaseIntelligenceOrchestrator,
) -> EvidenceAnalysisResult:
    req = EvidenceAnalysisRequest.model_validate(inp)
    mime = req.mime_type.lower().strip()
    if mime not in SUPPORTED_EVIDENCE_MIMES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported evidence MIME type '{req.mime_type}' for B02 analysis.",
        )

    _, system_prompt = CasePromptRegistry.get("evidence_analysis")
    completion = orchestrator.provider.complete_json(
        system_prompt=system_prompt,
        user_payload=req.model_dump(exclude={"inline_images"}),
        images=req.inline_images or None,
    )
    parsed = dict(completion.parsed)
    parsed["evidence_id"] = req.evidence_id
    parsed["mime_type"] = mime
    parsed["is_official_verification"] = False
    try:
        confidence = float(parsed.get("confidence", 0.6))
    except (TypeError, ValueError) as exc:
        raise CaseProviderError(
            code="MALFORMED_MODEL_RESPONSE",
            detail="Model evidence output contained invalid confidence value.",
            status_code=502,
            retryable=False,
        ) from exc
    parsed.setdefault("confidence_band", classify_confidence_band(confidence))
    try:
        result = EvidenceAnalysisResult.model_validate(parsed)
    except ValidationError as exc:
        raise CaseProviderError(
            code="MALFORMED_MODEL_RESPONSE",
            detail="Model evidence output failed structured contract validation.",
            status_code=502,
            retryable=False,
        ) from exc

    if context.session_id:
        orchestrator.memory.append_turn(
            session_id=context.session_id,
            owner_user_id=context.actor_user_id,
            role="tool_evidence",
            content=f"Analysed evidence {result.evidence_id} (confidence={result.confidence})",
        )
    return result


def ensure_b02_tool_registered(orchestrator: CaseIntelligenceOrchestrator) -> None:
    """Idempotently register B02's analyse_evidence tool on the orchestrator."""
    try:
        orchestrator.registry.get(CaseDomainToolName.ANALYSE_EVIDENCE)
    except HTTPException:
        orchestrator.registry.register(
            RegisteredTool(
                name=CaseDomainToolName.ANALYSE_EVIDENCE,
                allowed_scopes=frozenset(
                    {ActorScope.CITIZEN, ActorScope.OFFICER, ActorScope.SUPERVISOR}
                ),
                input_schema=EvidenceAnalysisRequest,
                output_schema=EvidenceAnalysisResult,
                handler=lambda inp, ctx: _handle_analyse_evidence(inp, ctx, orchestrator),
                description="Analyse C1/C2 citizen evidence cautiously without fabricating facts.",
            )
        )


def analyse_evidence_for_actor(
    orchestrator: CaseIntelligenceOrchestrator,
    req: EvidenceAnalysisRequest,
    context: CaseExecutionContext,
) -> EvidenceAnalysisResult:
    """Run B02 evidence analysis through B01 guardrails, tool registry, and audit."""
    ensure_b02_tool_registered(orchestrator)
    raw_payload = req.model_dump(exclude={"inline_images"})
    if req.inline_images:
        raw_payload["inline_images"] = list(req.inline_images)
    res = orchestrator.invoke_tool(
        CaseDomainToolName.ANALYSE_EVIDENCE,
        raw_payload,
        context,
        untrusted_text_fields=("citizen_description", "extracted_pdf_text", "filename"),
    )
    return EvidenceAnalysisResult.model_validate(res)


def _safe_untrusted_text(value: str | None, fallback: str) -> str:
    if not value or not value.strip():
        return ""
    if not inspect_untrusted_text(value).allowed:
        return fallback
    return value.strip()


def inspect_stored_grievance_attachment(
    *,
    orchestrator: CaseIntelligenceOrchestrator,
    context: CaseExecutionContext,
    attachment_id: str,
    mime_type: str,
    filename: str | None,
    file_size_bytes: int | None,
    citizen_description: str,
    raw_bytes: bytes,
) -> EvidenceAnalysisResult:
    """Server-side multimodal inspection for uploaded grievance evidence (staff-only)."""
    mime = mime_type.lower().strip()
    if mime not in SUPPORTED_EVIDENCE_MIMES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported evidence MIME type '{mime_type}' for B02 analysis.",
        )

    inline_images: list[tuple[str, str]] = []
    width_px: int | None = None
    height_px: int | None = None
    extracted_pdf: str | None = None

    if mime.startswith("image/"):
        norm_mime, b64, dims = normalize_image_for_vision(raw_bytes, mime)
        width_px, height_px = dims
        inline_images.append((norm_mime, b64))
    elif mime == "application/pdf":
        extracted_pdf = extract_pdf_text_excerpt(raw_bytes) or None
        if extracted_pdf:
            extracted_pdf = (
                _safe_untrusted_text(
                    extracted_pdf,
                    "[PDF text omitted due to untrusted instruction pattern]",
                )
                or None
            )

    safe_desc = _safe_untrusted_text(
        citizen_description,
        "[Citizen description omitted due to untrusted instruction pattern]",
    )[:2000]
    safe_name = (_safe_untrusted_text(filename, "evidence_attachment") or "evidence_attachment")[
        :255
    ]

    req = EvidenceAnalysisRequest(
        evidence_id=attachment_id,
        mime_type=mime,
        filename=safe_name,
        file_size_bytes=file_size_bytes,
        width_px=width_px,
        height_px=height_px,
        citizen_description=safe_desc,
        extracted_pdf_text=extracted_pdf,
        inline_images=inline_images,
    )
    return analyse_evidence_for_actor(orchestrator, req, context)
