"""B04: AI Classification, Triage & Routing Recommendations Service (Database-Backed Catalogue)."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field

from app.features.ai_case.contracts import (
    CaseDomainToolName,
    TriageRecommendationResult,
    classify_confidence_band,
    requires_human_review,
)
from app.features.ai_case.provider import CaseProviderError
from app.features.ai_case.runtime import (
    ActorScope,
    CaseExecutionContext,
    CaseIntelligenceOrchestrator,
    CasePromptRegistry,
    RegisteredTool,
)
from app.features.department_ai.classification_repository import PostgresClassificationRepository
from app.features.department_ai.classification_schemas import ClassificationCatalogue

CatalogueLoader = Callable[[UUID], ClassificationCatalogue]


class TriageRecommendRequest(BaseModel):
    """Input payload for B04 classification and routing recommendation."""

    draft_or_grievance_id: str = Field(..., min_length=1, max_length=128)
    title: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=5, max_length=5000)
    broad_locality: str | None = Field(default=None, max_length=120)
    broad_taluka: str | None = Field(default=None, max_length=120)
    is_sensitive: bool = False
    has_evidence: bool = False


def _default_catalogue_loader(
    orchestrator: CaseIntelligenceOrchestrator,
) -> CatalogueLoader:
    repo = PostgresClassificationRepository(orchestrator.settings)

    def _load(actor_user_id: UUID) -> ClassificationCatalogue:
        return repo.load_catalogue(actor_user_id)

    return _load


def _catalogue_prompt_context(catalogue: ClassificationCatalogue) -> dict[str, Any]:
    jur_by_id = catalogue.jurisdiction_by_id()
    return {
        "catalogue_version": catalogue.catalogue_version,
        "categories": [
            {
                "category_id": c.category_id,
                "category_name": c.category_name,
                "subcategory": c.subcategory,
                "responsible_department_code": c.source_department_id,
                "department_name": c.department_name,
                "sla_days": c.sla_days,
                "default_priority": c.default_priority,
                "sensitive": c.sensitive,
                "identity_hiding": c.identity_hiding,
                "policy_note": c.policy_note,
            }
            for c in catalogue.categories
        ],
        "departments": [
            {
                "source_department_id": d.source_department_id,
                "department_name": d.department_name,
                "service_scope": d.service_scope,
                "valid_jurisdictions": [
                    jur_by_id[jid].jurisdiction_code
                    for jid in d.jurisdiction_ids
                    if jid in jur_by_id
                ],
            }
            for d in catalogue.departments
        ],
        "jurisdictions": [
            {
                "jurisdiction_code": j.jurisdiction_code,
                "name": j.name,
                "level": j.jurisdiction_level,
            }
            for j in catalogue.jurisdictions
        ],
    }


def _parse_optional_confidence(raw: Any) -> float | None:
    """Parse model confidence strictly in [0.0, 1.0] without fabricating defaults."""
    if raw is None or isinstance(raw, bool):
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(val) or val < 0.0 or val > 1.0:
        return None
    return round(val, 2)


def _validate_against_catalogue(
    parsed: dict[str, Any],
    catalogue: ClassificationCatalogue,
    *,
    is_sensitive: bool,
) -> TriageRecommendationResult:
    cat_id = (
        str(parsed["recommended_category_id"]).strip()
        if parsed.get("recommended_category_id")
        else None
    )
    dept_code = (
        str(parsed["recommended_department_code"]).strip()
        if parsed.get("recommended_department_code")
        else None
    )
    jur_code = (
        str(parsed["recommended_jurisdiction_code"]).strip()
        if parsed.get("recommended_jurisdiction_code")
        else None
    )
    confidence = _parse_optional_confidence(parsed.get("confidence"))

    cat_map = catalogue.category_map()
    dept_map = catalogue.department_by_code()
    jur_map = catalogue.jurisdiction_by_code()

    cat_entry = cat_map.get(cat_id) if cat_id else None
    dept_entry = dept_map.get(cat_entry.source_department_id) if cat_entry else None
    jur_entry = jur_map.get(jur_code) if jur_code else None

    cat_valid = bool(cat_entry and dept_entry and cat_entry.source_department_id == dept_code)
    jur_valid = bool(
        jur_entry is not None
        and (
            dept_entry is None
            or not dept_entry.jurisdiction_ids
            or jur_entry.id in dept_entry.jurisdiction_ids
        )
    )
    confidence_valid = confidence is not None
    catalogue_validated = cat_valid and jur_valid and confidence_valid

    policy_sensitive = bool(
        is_sensitive
        or (cat_entry is not None and (cat_entry.sensitive or cat_entry.identity_hiding))
        or (cat_entry is not None and not cat_entry.auto_resolution_allowed)
    )
    needs_review = (
        requires_human_review(confidence, is_sensitive=policy_sensitive) or not catalogue_validated
    )

    guidelines = list(parsed.get("service_guidelines", []) or [])
    if not guidelines and cat_entry and cat_entry.policy_note:
        guidelines = [cat_entry.policy_note]
    missing_details = list(parsed.get("missing_details", []) or [])
    if not confidence_valid:
        missing_details.append("Model confidence was missing or outside [0.0, 1.0].")

    return TriageRecommendationResult(
        draft_or_grievance_id=parsed["draft_or_grievance_id"],
        recommended_category_id=cat_entry.category_id if cat_valid and cat_entry else None,
        recommended_subcategory=(cat_entry.subcategory if cat_valid and cat_entry else None),
        recommended_department_code=(
            cat_entry.source_department_id if cat_valid and cat_entry else None
        ),
        recommended_jurisdiction_code=(
            jur_entry.jurisdiction_code if jur_valid and jur_entry else None
        ),
        recommended_priority=parsed.get("recommended_priority", "MEDIUM"),
        urgency_rationale=parsed.get("urgency_rationale", "Requires triage review."),
        missing_details=missing_details,
        service_guidelines=guidelines,
        confidence=confidence,
        confidence_band=classify_confidence_band(confidence),
        catalogue_validated=catalogue_validated,
        requires_human_review=needs_review,
        is_autonomous_assignment=False,
    )


def _handle_recommend_triage(
    inp: BaseModel,
    context: CaseExecutionContext,
    orchestrator: CaseIntelligenceOrchestrator,
    catalogue_loader: CatalogueLoader,
) -> TriageRecommendationResult:
    req = TriageRecommendRequest.model_validate(inp)
    try:
        actor_uuid = UUID(context.actor_user_id)
    except ValueError:
        actor_uuid = UUID("00000000-0000-0000-0000-000000000000")

    try:
        catalogue = catalogue_loader(actor_uuid)
    except HTTPException:
        raise
    except Exception as exc:
        raise CaseProviderError(
            code="CATALOGUE_UNAVAILABLE",
            detail=f"Database classification catalogue is unavailable: {exc}",
            status_code=503,
            retryable=True,
        ) from exc

    _, system_prompt = CasePromptRegistry.get("triage")
    user_payload = req.model_dump()
    user_payload["catalogue"] = _catalogue_prompt_context(catalogue)
    completion = orchestrator.provider.complete_json(
        system_prompt=system_prompt,
        user_payload=user_payload,
    )
    parsed = dict(completion.parsed)
    parsed["draft_or_grievance_id"] = req.draft_or_grievance_id
    try:
        return _validate_against_catalogue(parsed, catalogue, is_sensitive=req.is_sensitive)
    except (TypeError, ValueError) as exc:
        raise CaseProviderError(
            code="MALFORMED_MODEL_RESPONSE",
            detail="Model triage output could not be validated against schema.",
            status_code=502,
            retryable=False,
        ) from exc


def ensure_b04_tool_registered(
    orchestrator: CaseIntelligenceOrchestrator,
    catalogue_loader: CatalogueLoader | None = None,
) -> None:
    """Register or refresh B04 recommend_triage tool with live DB catalogue."""
    resolved_loader = catalogue_loader or _default_catalogue_loader(orchestrator)
    orchestrator._b04_catalogue_loader = resolved_loader  # type: ignore[attr-defined]
    try:
        orchestrator.registry.get(CaseDomainToolName.RECOMMEND_TRIAGE)
    except HTTPException:
        orchestrator.registry.register(
            RegisteredTool(
                name=CaseDomainToolName.RECOMMEND_TRIAGE,
                allowed_scopes=frozenset(
                    {ActorScope.CITIZEN, ActorScope.OFFICER, ActorScope.SUPERVISOR}
                ),
                input_schema=TriageRecommendRequest,
                output_schema=TriageRecommendationResult,
                handler=lambda inp, ctx: _handle_recommend_triage(
                    inp,
                    ctx,
                    orchestrator,
                    getattr(orchestrator, "_b04_catalogue_loader", resolved_loader),
                ),
                description=(
                    "Recommend live database-catalogue-validated category, department, "
                    "jurisdiction, and priority without autonomous assignment."
                ),
            )
        )


def recommend_triage_for_actor(
    orchestrator: CaseIntelligenceOrchestrator,
    req: TriageRecommendRequest,
    context: CaseExecutionContext,
    *,
    catalogue_loader: CatalogueLoader | None = None,
) -> TriageRecommendationResult:
    ensure_b04_tool_registered(orchestrator, catalogue_loader=catalogue_loader)
    res = orchestrator.invoke_tool(
        CaseDomainToolName.RECOMMEND_TRIAGE,
        req.model_dump(),
        context,
        untrusted_text_fields=("title", "description"),
    )
    return TriageRecommendationResult.model_validate(res)
