"""B08: Resolution Verification & Citizen Dispute/Reopen Assistance."""

from __future__ import annotations

from fastapi import HTTPException
from pydantic import BaseModel, Field

from app.features.ai_case.contracts import (
    CaseDomainToolName,
    ResolutionVerificationResult,
)
from app.features.ai_case.runtime import (
    ActorScope,
    CaseExecutionContext,
    CaseIntelligenceOrchestrator,
    RegisteredTool,
)


class ResolutionVerifyRequest(BaseModel):
    """Input payload comparing original grievance against officer resolution."""

    grievance_id: str = Field(..., min_length=1, max_length=128)
    original_title: str = Field(..., min_length=3, max_length=200)
    original_description: str = Field(..., min_length=5, max_length=5000)
    officer_resolution_notes: str = Field(default="", max_length=5000)
    resolution_evidence_attached: bool = False
    citizen_feedback_note: str | None = Field(default=None, max_length=2000)


def _tokenize(text: str) -> set[str]:
    cleaned = "".join(ch.lower() if ch.isalnum() else " " for ch in text)
    return {tok for tok in cleaned.split() if len(tok) > 3}


def _contains_non_ascii_script(text: str) -> bool:
    return any(ord(ch) > 127 for ch in text)


def _handle_verify_resolution(
    inp: BaseModel,
    _context: CaseExecutionContext,
    _orchestrator: CaseIntelligenceOrchestrator,
) -> ResolutionVerificationResult:
    req = ResolutionVerifyRequest.model_validate(inp)
    officer_note = req.officer_resolution_notes.strip()
    has_officer_notes = len(officer_note) >= 5

    orig_tokens = _tokenize(f"{req.original_title} {req.original_description}")
    res_tokens = _tokenize(officer_note) if has_officer_notes else set()
    overlap = orig_tokens & res_tokens
    cross_script = (
        has_officer_notes
        and len(overlap) == 0
        and (
            _contains_non_ascii_script(f"{req.original_title} {req.original_description}")
            or _contains_non_ascii_script(officer_note)
        )
    )

    addressed: list[str] = []
    unresolved: list[str] = []

    if not has_officer_notes:
        unresolved.append("Official officer resolution notes are missing from the status history.")
    elif cross_script:
        unresolved.append(
            "Cross-language or non-Latin wording cannot be verified reliably by lexical overlap "
            "alone; human confirmation is recommended."
        )
    elif overlap:
        addressed.append(
            f"Officer resolution note shares issue terms ({', '.join(sorted(overlap)[:5])}); "
            "this deterministic overlap check is non-binding."
        )
    else:
        unresolved.append(
            "Officer resolution notes do not clearly reference the specific issue described."
        )

    if req.resolution_evidence_attached:
        addressed.append(
            "Post-resolution attachment timestamp is present, though file content and visual "
            "proof were not automatically inspected."
        )
    else:
        unresolved.append("No post-resolution photo or inspection proof attached.")

    citizen_unhappy = bool(
        req.citizen_feedback_note
        and any(
            kw in req.citizen_feedback_note.lower()
            for kw in ("not fixed", "still", "incomplete", "reopen", "broken", "अधूरा", "अपूर्ण")
        )
    )
    if citizen_unhappy:
        unresolved.append(f"Citizen feedback indicates ongoing issue: {req.citizen_feedback_note}")

    recommends_reopen = bool(
        citizen_unhappy or not has_officer_notes or cross_script or len(overlap) == 0
    )
    if not has_officer_notes or cross_script:
        confidence = 0.35
    elif not unresolved:
        # Honest ceiling for deterministic keyword + attachment-metadata checks (no media AI)
        confidence = 0.65
    else:
        confidence = 0.45

    note_excerpt = (
        f"Official officer note: '{officer_note[:200]}'."
        if has_officer_notes
        else "Official officer resolution notes were not recorded in the status timeline."
    )
    post_summary = (
        "Keyword comparison found matching issue terms and a post-resolution attachment timestamp, "
        "though media content is not visually inspected. Please verify the physical outcome before "
        "confirming."
        if req.resolution_evidence_attached
        else "Keyword comparison found matching issue terms in the officer note, though no "
        "post-resolution attachment timestamp was detected. Please visually inspect the outcome "
        "before confirming."
    )
    citizen_explanation = (
        f"Deterministic checklist comparison (not visual AI media inspection). {note_excerpt} "
        + (
            "Some points remain unverified or disputed; you may share feedback or submit a "
            "formal dispute for human review."
            if recommends_reopen
            else post_summary
        )
    )

    return ResolutionVerificationResult(
        grievance_id=req.grievance_id,
        resolution_summary=(
            officer_note[:400]
            if has_officer_notes
            else "No official officer resolution notes recorded."
        ),
        addressed_points=addressed,
        unresolved_points=unresolved,
        citizen_explanation=citizen_explanation,
        recommends_reopen_or_dispute=recommends_reopen,
        confidence=confidence,
        official_status_changed=False,
    )


def ensure_b08_tool_registered(orchestrator: CaseIntelligenceOrchestrator) -> None:
    """Idempotently register B08 verify_resolution tool."""
    try:
        orchestrator.registry.get(CaseDomainToolName.VERIFY_RESOLUTION)
    except HTTPException:
        orchestrator.registry.register(
            RegisteredTool(
                name=CaseDomainToolName.VERIFY_RESOLUTION,
                allowed_scopes=frozenset(
                    {ActorScope.CITIZEN, ActorScope.OFFICER, ActorScope.SUPERVISOR}
                ),
                input_schema=ResolutionVerifyRequest,
                output_schema=ResolutionVerificationResult,
                handler=lambda inp, ctx: _handle_verify_resolution(inp, ctx, orchestrator),
                description=(
                    "Compare officer resolution against original grievance without changing status."
                ),
            )
        )


def verify_resolution_for_actor(
    orchestrator: CaseIntelligenceOrchestrator,
    req: ResolutionVerifyRequest,
    context: CaseExecutionContext,
) -> ResolutionVerificationResult:
    ensure_b08_tool_registered(orchestrator)
    res = orchestrator.invoke_tool(
        CaseDomainToolName.VERIFY_RESOLUTION,
        req.model_dump(),
        context,
        untrusted_text_fields=("original_description", "citizen_feedback_note"),
    )
    return ResolutionVerificationResult.model_validate(res)
