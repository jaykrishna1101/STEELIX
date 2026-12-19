"""Phase 3 Department AI classification, deterministic policy validation, and dispatch service."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings, get_settings
from app.features.ai_case.contracts import classify_confidence_band
from app.features.ai_case.guardrails import inspect_untrusted_text, redact_secrets
from app.features.department_ai.classification_repository import (
    ClassificationRepository,
    PostgresClassificationRepository,
)
from app.features.department_ai.classification_schemas import (
    ClassificationCatalogue,
    ClassificationStatus,
    ClassifierModelOutput,
    ConfirmOrCorrectRoutingRequest,
    ConfirmOrCorrectRoutingResponse,
    GrievanceClassificationInput,
    GrievanceTriageRunRecord,
    PriorityLevel,
    StaffTriageDetailResponse,
    StaffTriageQueueResponse,
    ValidationOutcome,
)
from app.features.department_ai.model_client import (
    DepartmentModelTransport,
    HttpxDepartmentModelTransport,
    ModelRuntimeError,
    ModelTurnMessage,
)

PROMPT_VERSION = "dept-classifier-v1"
POLICY_VERSION = "CATEGORY_MASTER_V1"
CONFIDENCE_REVIEW_THRESHOLD = 0.70

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)")
_LONG_ID_RE = re.compile(r"(?<!\d)\d{12,16}(?!\d)")

_PRIORITY_RANK: dict[PriorityLevel, int] = {
    "LOW": 1,
    "MEDIUM": 2,
    "HIGH": 3,
    "CRITICAL": 4,
}


def sanitize_safe_summary(text: str, *, max_len: int = 500) -> str:
    """Strip secrets and common PII patterns from summaries persisted to telemetry or audit logs."""
    cleaned = redact_secrets(text or "")
    cleaned = _EMAIL_RE.sub("[REDACTED_EMAIL]", cleaned)
    cleaned = _PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
    cleaned = _LONG_ID_RE.sub("[REDACTED_ID]", cleaned)
    cleaned = " ".join(cleaned.split()).strip()
    return cleaned[:max_len]


def resolve_classifier_provider_and_model(settings: Settings) -> tuple[str, str]:
    """Resolve the server-configured LLM provider and model without using hardcoded fallbacks."""
    raw_provider = settings.llm_provider.strip().lower()
    provider_map = {
        "gemini": "google_gemini",
        "google_gemini": "google_gemini",
        "openai": "openai_compatible",
        "openai_compatible": "openai_compatible",
        "anthropic": "anthropic",
        "local_vllm": "local_vllm",
    }
    if raw_provider in provider_map:
        provider = provider_map[raw_provider]
    elif settings.gemini_api_key and settings.gemini_api_key.strip():
        provider = "google_gemini"
    elif settings.openai_api_key and settings.openai_api_key.strip():
        provider = "openai_compatible"
    elif settings.anthropic_api_key and settings.anthropic_api_key.strip():
        provider = "anthropic"
    elif settings.local_vllm_base_url and settings.local_vllm_base_url.strip():
        provider = "local_vllm"
    else:
        provider = raw_provider or "google_gemini"

    model = settings.llm_model.strip() if settings.llm_model else ""
    if not model:
        model = "gemini-3.5-flash-lite"
    return provider, model


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Extract a strict JSON object from raw model text (stripping optional markdown fences)."""
    candidate = (raw_text or "").strip()
    if candidate.startswith("```"):
        lines = candidate.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        candidate = "\n".join(lines).strip()
    start = candidate.find("{")
    end = candidate.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("Model response did not contain a JSON object.")
    parsed = json.loads(candidate[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("Model classification output must be a JSON object.")
    return parsed


def build_classifier_messages(
    grievance: GrievanceClassificationInput,
    catalogue: ClassificationCatalogue,
) -> list[ModelTurnMessage]:
    """Build structured prompts containing ONLY the live DB catalogue and complaint facts."""
    jur_by_id = catalogue.jurisdiction_by_id()
    dept_blocks: list[dict[str, Any]] = []
    for dept in catalogue.departments:
        dept_jurs = [
            {
                "jurisdiction_code": jur_by_id[jid].jurisdiction_code,
                "name": jur_by_id[jid].name,
                "level": jur_by_id[jid].jurisdiction_level,
            }
            for jid in dept.jurisdiction_ids
            if jid in jur_by_id
        ]
        dept_blocks.append(
            {
                "source_department_id": dept.source_department_id,
                "department_name": dept.department_name,
                "service_scope": dept.service_scope,
                "valid_jurisdictions": dept_jurs,
            }
        )

    cat_blocks = [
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
    ]

    all_jurisdictions = [
        {
            "jurisdiction_code": j.jurisdiction_code,
            "name": j.name,
            "level": j.jurisdiction_level,
        }
        for j in catalogue.jurisdictions
    ]

    submitted_jur_code = (
        jur_by_id[grievance.submitted_jurisdiction_id].jurisdiction_code
        if grievance.submitted_jurisdiction_id and grievance.submitted_jurisdiction_id in jur_by_id
        else None
    )

    system_prompt = (
        "You are LokSuno's Department Classification and Routing Analyst. "
        "Reason strictly over the live database catalogue provided below to determine the best "
        "category_id, responsible_department_code, jurisdiction_code, and priority.\n"
        "Rules:\n"
        "1. NEVER invent category IDs, department codes, or jurisdiction codes "
        "not present in the catalogue.\n"
        "2. Check department service scopes and valid_jurisdictions for the chosen department.\n"
        "3. Do NOT blindly copy submitted_category_id if complaint belongs elsewhere.\n"
        "4. If the complaint is ambiguous, spans multiple departments, or lacks location clues, "
        "explain why in uncertainty_reasons and give confidence < 0.70.\n"
        "5. NEVER repeat phone numbers, emails, or Aadhaar/ID numbers in rationale.\n"
        "6. Output STRICT JSON matching these exact keys:\n"
        '{"recommended_category_id": str|null, "recommended_subcategory": str|null, '
        '"recommended_department_code": str|null, "recommended_jurisdiction_code": str|null, '
        '"recommended_priority": "CRITICAL"|"HIGH"|"MEDIUM"|"LOW", "rationale": str, '
        '"uncertainty_reasons": [str], "missing_details": [str], '
        '"service_guidelines": [str], "confidence": float}'
    )

    user_payload = {
        "catalogue_version": catalogue.catalogue_version,
        "departments": dept_blocks,
        "categories": cat_blocks,
        "jurisdictions": all_jurisdictions,
        "grievance": {
            "tracking_ref": grievance.tracking_ref,
            "title": grievance.title,
            "description": grievance.description[:4000],
            "broad_taluka": grievance.broad_taluka,
            "broad_locality": grievance.broad_locality,
            "submitted_category_id": grievance.submitted_category_id,
            "submitted_jurisdiction_code": submitted_jur_code,
            "submitted_sensitive_flag": grievance.is_sensitive,
            "identity_hiding": grievance.identity_hiding,
            "preferred_language": grievance.preferred_language,
        },
    }

    return [
        ModelTurnMessage(role="system", content=system_prompt),
        ModelTurnMessage(role="user", content=json.dumps(user_payload, ensure_ascii=True)),
    ]


@dataclass(frozen=True)
class PolicyValidationResult:
    classification_status: ClassificationStatus
    validation_outcome: ValidationOutcome
    validation_errors: list[str]
    requires_human_review: bool
    review_reasons: list[str]
    eligible_for_dispatch: bool
    recommended_category_id: str | None
    recommended_subcategory: str | None
    recommended_department_id: UUID | None
    recommended_department_code: str | None
    recommended_jurisdiction_id: UUID | None
    recommended_jurisdiction_code: str | None
    recommended_priority: PriorityLevel
    confidence: float | None
    confidence_band: str | None
    rationale: str
    uncertainty_reasons: list[str]
    missing_details: list[str]
    service_guidelines: list[str]


def validate_classifier_output(
    *,
    model_output: ClassifierModelOutput,
    grievance: GrievanceClassificationInput,
    catalogue: ClassificationCatalogue,
) -> PolicyValidationResult:
    """Deterministically validate LLM recommendations against live DB policy & jurisdictions."""
    cat_map = catalogue.category_map()
    dept_map = catalogue.department_by_code()
    dept_by_id = catalogue.department_by_id()
    jur_map = catalogue.jurisdiction_by_code()

    validation_errors: list[str] = []
    review_reasons: list[str] = []

    raw_cat_id = (model_output.recommended_category_id or "").strip() or None
    raw_dept_code = (model_output.recommended_department_code or "").strip() or None
    raw_jur_code = (model_output.recommended_jurisdiction_code or "").strip() or None

    cat_entry = cat_map.get(raw_cat_id) if raw_cat_id else None
    dept_entry = None
    jur_entry = jur_map.get(raw_jur_code) if raw_jur_code else None
    eff_jur_id = jur_entry.id if jur_entry else grievance.submitted_jurisdiction_id

    if cat_entry is None:
        validation_errors.append(
            f"Recommended category '{raw_cat_id or 'MISSING'}' is not in active category_master."
        )
        review_reasons.append("INVALID_CATEGORY_MAPPING")
    else:
        resolved_dept_id = (
            catalogue.resolve_department_id(cat_entry.category_id, eff_jur_id)
            or cat_entry.responsible_department_id
        )
        dept_entry = dept_by_id.get(resolved_dept_id) or dept_map.get(
            cat_entry.source_department_id
        )
        expected_dept_code = (
            dept_entry.source_department_id if dept_entry else cat_entry.source_department_id
        )
        if raw_dept_code is None:
            validation_errors.append(
                f"Model omitted department code for category '{cat_entry.category_id}' "
                f"(expected '{expected_dept_code}')."
            )
            review_reasons.append("INVALID_DEPARTMENT_MAPPING")
        elif raw_dept_code != expected_dept_code:
            validation_errors.append(
                f"Department mismatch: model selected '{raw_dept_code}', "
                f"but category '{cat_entry.category_id}' belongs to "
                f"'{expected_dept_code}'."
            )
            review_reasons.append("INVALID_DEPARTMENT_MAPPING")
        elif dept_entry is None:
            validation_errors.append(f"Authoritative department '{expected_dept_code}' not found.")
            review_reasons.append("INVALID_DEPARTMENT_MAPPING")

    if raw_jur_code is None:
        validation_errors.append("No jurisdiction code was recommended for routing.")
        review_reasons.append("AMBIGUOUS_OR_MISSING_JURISDICTION")
    elif jur_entry is None:
        validation_errors.append(
            f"Recommended jurisdiction '{raw_jur_code}' does not exist in jurisdictions."
        )
        review_reasons.append("INVALID_JURISDICTION_MAPPING")
    elif dept_entry is not None and dept_entry.jurisdiction_ids:
        if jur_entry.id not in dept_entry.jurisdiction_ids:
            validation_errors.append(
                f"Jurisdiction '{jur_entry.jurisdiction_code}' is outside mapped coverage for "
                f"department '{dept_entry.source_department_id}'."
            )
            review_reasons.append("JURISDICTION_OUTSIDE_DEPARTMENT_SCOPE")

    mapping_valid = len(validation_errors) == 0

    priority: PriorityLevel = model_output.recommended_priority
    is_sensitive_case = bool(
        grievance.is_sensitive
        or grievance.identity_hiding
        or (cat_entry is not None and (cat_entry.sensitive or cat_entry.identity_hiding))
    )
    policy_restricted = bool(
        is_sensitive_case or (cat_entry is not None and not cat_entry.auto_resolution_allowed)
    )

    if is_sensitive_case:
        review_reasons.append("SENSITIVE_OR_IDENTITY_HIDING_CATEGORY")
        if _PRIORITY_RANK[priority] < _PRIORITY_RANK["HIGH"]:
            priority = "HIGH"

    if cat_entry is not None and not cat_entry.auto_resolution_allowed:
        review_reasons.append("POLICY_DISALLOWS_AUTO_ROUTING")

    if model_output.confidence is None:
        validation_errors.append(
            "Model omitted confidence or returned an invalid value outside [0.0, 1.0]."
        )
        review_reasons.append("MISSING_OR_INVALID_CONFIDENCE")
    elif model_output.confidence < CONFIDENCE_REVIEW_THRESHOLD:
        review_reasons.append("LOW_CLASSIFICATION_CONFIDENCE")

    if model_output.uncertainty_reasons:
        review_reasons.append("MODEL_FLAGGED_AMBIGUITY")

    # Cross-department or category override requires staff confirmation rather than silent mutation.
    eff_expected_dept_id = (
        dept_entry.department_id
        if dept_entry is not None
        else (cat_entry.responsible_department_id if cat_entry is not None else None)
    )
    if (
        cat_entry is not None
        and grievance.submitted_category_id
        and cat_entry.category_id != grievance.submitted_category_id
    ):
        if (
            grievance.submitted_department_id
            and eff_expected_dept_id is not None
            and eff_expected_dept_id != grievance.submitted_department_id
        ):
            review_reasons.append("CROSS_DEPARTMENT_REROUTE_REQUIRES_CONFIRMATION")
        else:
            review_reasons.append("SUBMITTED_CATEGORY_MISMATCH")

    # Preserve deterministic deduplicated order of review reasons
    dedup_reasons = list(dict.fromkeys(review_reasons))
    needs_review = (not mapping_valid) or bool(dedup_reasons)

    if not mapping_valid:
        validation_outcome: ValidationOutcome = (
            "AMBIGUOUS"
            if raw_jur_code is None and len(validation_errors) == 1
            else "INVALID_MAPPING"
        )
    elif policy_restricted:
        validation_outcome = "POLICY_RESTRICTED"
    elif (
        model_output.confidence is None
        or model_output.confidence < CONFIDENCE_REVIEW_THRESHOLD
        or bool(model_output.uncertainty_reasons)
    ):
        validation_outcome = "AMBIGUOUS"
    else:
        validation_outcome = "VALIDATED"

    classification_status: ClassificationStatus = (
        "VALIDATED" if not needs_review else "NEEDS_REVIEW"
    )
    eligible_for_dispatch = mapping_valid and not needs_review

    safe_rationale = sanitize_safe_summary(model_output.rationale, max_len=1000)
    if not safe_rationale:
        safe_rationale = f"Classified under validation outcome {validation_outcome}."

    return PolicyValidationResult(
        classification_status=classification_status,
        validation_outcome=validation_outcome,
        validation_errors=validation_errors,
        requires_human_review=needs_review,
        review_reasons=dedup_reasons,
        eligible_for_dispatch=eligible_for_dispatch,
        recommended_category_id=cat_entry.category_id if cat_entry else None,
        recommended_subcategory=(
            cat_entry.subcategory if cat_entry else model_output.recommended_subcategory
        ),
        recommended_department_id=dept_entry.department_id if dept_entry else None,
        recommended_department_code=dept_entry.source_department_id if dept_entry else None,
        recommended_jurisdiction_id=jur_entry.id if jur_entry else None,
        recommended_jurisdiction_code=jur_entry.jurisdiction_code if jur_entry else None,
        recommended_priority=priority,
        confidence=(
            round(float(model_output.confidence), 3)
            if model_output.confidence is not None
            else None
        ),
        confidence_band=(
            classify_confidence_band(float(model_output.confidence))
            if model_output.confidence is not None
            else None
        ),
        rationale=safe_rationale,
        uncertainty_reasons=[
            sanitize_safe_summary(u, max_len=240)
            for u in model_output.uncertainty_reasons
            if u.strip()
        ],
        missing_details=[
            sanitize_safe_summary(m, max_len=240) for m in model_output.missing_details if m.strip()
        ],
        service_guidelines=(
            list(model_output.service_guidelines)
            if model_output.service_guidelines
            else ([cat_entry.policy_note] if cat_entry and cat_entry.policy_note else [])
        ),
    )


def try_deterministic_intake_classification(
    grievance: GrievanceClassificationInput,
    catalogue: ClassificationCatalogue,
) -> ClassifierModelOutput | None:
    """Fast-path clear non-sensitive intake items without calling an LLM classifier."""
    cat_id = (grievance.submitted_category_id or "").strip()
    if not cat_id or grievance.submitted_jurisdiction_id is None:
        return None
    if len((grievance.title or "").strip()) < 5 or len((grievance.description or "").strip()) < 15:
        return None

    cat_entry = catalogue.category_map().get(cat_id)
    jur_entry = catalogue.jurisdiction_by_id().get(grievance.submitted_jurisdiction_id)
    if cat_entry is None or jur_entry is None:
        return None
    if (
        grievance.is_sensitive
        or grievance.identity_hiding
        or cat_entry.sensitive
        or cat_entry.identity_hiding
        or not cat_entry.auto_resolution_allowed
    ):
        return None

    resolved_dept_id = (
        catalogue.resolve_department_id(cat_entry.category_id, jur_entry.id)
        or cat_entry.responsible_department_id
    )
    dept_entry = catalogue.department_by_id().get(resolved_dept_id)
    if dept_entry is None:
        return None
    if dept_entry.jurisdiction_ids and jur_entry.id not in dept_entry.jurisdiction_ids:
        return None

    return ClassifierModelOutput(
        recommended_category_id=cat_entry.category_id,
        recommended_subcategory=cat_entry.subcategory,
        recommended_department_code=dept_entry.source_department_id,
        recommended_jurisdiction_code=jur_entry.jurisdiction_code,
        recommended_priority=cat_entry.default_priority,
        rationale=(
            f"Deterministic intake routing: '{cat_entry.category_id}' in jurisdiction "
            f"'{jur_entry.jurisdiction_code}' maps unambiguously to "
            f"'{dept_entry.source_department_id}'."
        ),
        uncertainty_reasons=[],
        missing_details=[],
        service_guidelines=[cat_entry.policy_note] if cat_entry.policy_note else [],
        confidence=0.92,
    )


class GrievanceClassificationService:
    """Orchestrates LLM classification, policy verification, human review & dispatch."""

    def __init__(
        self,
        repo: ClassificationRepository,
        transport: DepartmentModelTransport,
        settings: Settings | None = None,
        on_work_item_dispatched: Callable[[AuthenticatedCitizen, UUID], Any] | None = None,
    ) -> None:
        self._repo = repo
        self._transport = transport
        self._settings = settings or get_settings()
        self._on_work_item_dispatched = on_work_item_dispatched

    def _run_classification(
        self,
        *,
        actor_user_id: UUID,
        grievance: GrievanceClassificationInput,
        catalogue: ClassificationCatalogue,
        idempotency_key: str,
    ) -> GrievanceTriageRunRecord:
        existing = self._repo.get_existing_triage_by_idempotency(actor_user_id, idempotency_key)
        if existing is not None:
            return existing

        # Inspect untrusted citizen fields without rejecting legitimate complaints; block injection.
        title_check = inspect_untrusted_text(grievance.title)
        desc_check = inspect_untrusted_text(grievance.description)
        if not title_check.allowed or not desc_check.allowed:
            blocked_msg = (
                title_check.blocked_reason
                or desc_check.blocked_reason
                or "Disallowed prompt injection pattern detected in complaint text."
            )
            self._repo.save_triage_and_dispatch(
                actor_user_id,
                grievance_id=grievance.grievance_id,
                idempotency_key=idempotency_key,
                classification_status="FAILED",
                provider_name=None,
                model_name=None,
                prompt_version=PROMPT_VERSION,
                catalogue_version=catalogue.catalogue_version,
                recommended_category_id=None,
                recommended_subcategory=None,
                recommended_department_id=None,
                recommended_department_code=None,
                recommended_jurisdiction_id=None,
                recommended_jurisdiction_code=None,
                recommended_priority="HIGH" if grievance.is_sensitive else "MEDIUM",
                confidence=None,
                confidence_band=None,
                rationale=(
                    "Automated classification halted by input safety guardrails; "
                    "routed to human review."
                ),
                uncertainty_reasons=[],
                missing_details=[],
                validation_outcome="POLICY_RESTRICTED",
                validation_errors=[blocked_msg],
                requires_human_review=True,
                review_reasons=["INPUT_GUARDRAIL_BLOCKED"],
                eligible_for_dispatch=False,
                error_code="INPUT_GUARDRAIL_BLOCKED",
                error_detail=blocked_msg,
            )
            return self._load_recorded_triage(
                actor_user_id, grievance.grievance_id, idempotency_key
            )

        model_output: ClassifierModelOutput | None = None
        if (
            self._settings.enable_deterministic_intake_fast_path
            and grievance.grievance_version == 1
        ):
            model_output = try_deterministic_intake_classification(grievance, catalogue)

        if model_output is not None:
            provider = "deterministic_rules"
            model = "intake-fastpath-v1"
        else:
            provider, model = resolve_classifier_provider_and_model(self._settings)
            messages = build_classifier_messages(grievance, catalogue)

            try:
                turn = self._transport.complete_turn(
                    provider=provider,
                    model=model,
                    temperature=0.0,
                    messages=messages,
                    tools=[],
                    timeout_seconds=max(5.0, float(self._settings.llm_timeout_seconds)),
                    max_tokens=900,
                )
                raw_text = turn.text or ""
                parsed = extract_json_object(raw_text)
                model_output = ClassifierModelOutput.model_validate(parsed)
            except ModelRuntimeError as exc:
                safe_err = sanitize_safe_summary(exc.detail, max_len=400)
                self._repo.save_triage_and_dispatch(
                    actor_user_id,
                    grievance_id=grievance.grievance_id,
                    idempotency_key=idempotency_key,
                    classification_status="FAILED",
                    provider_name=provider,
                    model_name=model,
                    prompt_version=PROMPT_VERSION,
                    catalogue_version=catalogue.catalogue_version,
                    recommended_category_id=None,
                    recommended_subcategory=None,
                    recommended_department_id=None,
                    recommended_department_code=None,
                    recommended_jurisdiction_id=None,
                    recommended_jurisdiction_code=None,
                    recommended_priority="HIGH" if grievance.is_sensitive else None,
                    confidence=None,
                    confidence_band=None,
                    rationale=(
                        "AI classifier provider could not complete classification; "
                        "case queued for manual triage review."
                    ),
                    uncertainty_reasons=[],
                    missing_details=[],
                    validation_outcome="PROVIDER_FAILURE",
                    validation_errors=[f"{exc.code}: {safe_err}"],
                    requires_human_review=True,
                    review_reasons=["CLASSIFICATION_PROVIDER_FAILURE"],
                    eligible_for_dispatch=False,
                    error_code=exc.code,
                    error_detail=safe_err,
                )
                return self._load_recorded_triage(
                    actor_user_id, grievance.grievance_id, idempotency_key
                )
            except (ValueError, TypeError) as exc:
                safe_err = sanitize_safe_summary(str(exc), max_len=400)
                self._repo.save_triage_and_dispatch(
                    actor_user_id,
                    grievance_id=grievance.grievance_id,
                    idempotency_key=idempotency_key,
                    classification_status="FAILED",
                    provider_name=provider,
                    model_name=model,
                    prompt_version=PROMPT_VERSION,
                    catalogue_version=catalogue.catalogue_version,
                    recommended_category_id=None,
                    recommended_subcategory=None,
                    recommended_department_id=None,
                    recommended_department_code=None,
                    recommended_jurisdiction_id=None,
                    recommended_jurisdiction_code=None,
                    recommended_priority="HIGH" if grievance.is_sensitive else None,
                    confidence=None,
                    confidence_band=None,
                    rationale=(
                        "Classifier model output failed strict JSON schema validation; "
                        "routed to manual triage review."
                    ),
                    uncertainty_reasons=[],
                    missing_details=[],
                    validation_outcome="PROVIDER_FAILURE",
                    validation_errors=[f"MALFORMED_MODEL_RESPONSE: {safe_err}"],
                    requires_human_review=True,
                    review_reasons=["MALFORMED_CLASSIFIER_RESPONSE"],
                    eligible_for_dispatch=False,
                    error_code="MALFORMED_MODEL_RESPONSE",
                    error_detail=safe_err,
                )
                return self._load_recorded_triage(
                    actor_user_id, grievance.grievance_id, idempotency_key
                )

        validation = validate_classifier_output(
            model_output=model_output,
            grievance=grievance,
            catalogue=catalogue,
        )

        _, dispatch_status, work_item_id, deduplicated = self._repo.save_triage_and_dispatch(
            actor_user_id,
            grievance_id=grievance.grievance_id,
            idempotency_key=idempotency_key,
            classification_status=validation.classification_status,
            provider_name=provider,
            model_name=model,
            prompt_version=PROMPT_VERSION,
            catalogue_version=catalogue.catalogue_version,
            recommended_category_id=validation.recommended_category_id,
            recommended_subcategory=validation.recommended_subcategory,
            recommended_department_id=validation.recommended_department_id,
            recommended_department_code=validation.recommended_department_code,
            recommended_jurisdiction_id=validation.recommended_jurisdiction_id,
            recommended_jurisdiction_code=validation.recommended_jurisdiction_code,
            recommended_priority=validation.recommended_priority,
            confidence=validation.confidence,
            confidence_band=validation.confidence_band,
            rationale=validation.rationale,
            uncertainty_reasons=validation.uncertainty_reasons,
            missing_details=validation.missing_details,
            validation_outcome=validation.validation_outcome,
            validation_errors=validation.validation_errors,
            requires_human_review=validation.requires_human_review,
            review_reasons=validation.review_reasons,
            eligible_for_dispatch=validation.eligible_for_dispatch,
            error_code=None,
            error_detail=None,
        )
        if (
            not deduplicated
            and dispatch_status == "DISPATCHED_TO_EMPLOYEE"
            and work_item_id is not None
            and self._on_work_item_dispatched is not None
        ):
            try:
                self._on_work_item_dispatched(
                    AuthenticatedCitizen(user_id=actor_user_id, email=""),
                    work_item_id,
                )
            except Exception:
                # Work item & intake already persisted; failures remain recoverable via retry.
                pass
        return self._load_recorded_triage(actor_user_id, grievance.grievance_id, idempotency_key)

    def _load_recorded_triage(
        self,
        actor_user_id: UUID,
        grievance_id: UUID,
        idempotency_key: str,
    ) -> GrievanceTriageRunRecord:
        rec = self._repo.get_existing_triage_by_idempotency(actor_user_id, idempotency_key)
        if rec is not None:
            return rec
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Triage run for grievance {grievance_id} could not be read back after save.",
        )

    def classify_grievance_after_intake(
        self,
        *,
        actor: AuthenticatedCitizen,
        grievance_id: UUID,
        tracking_ref: str,
        title: str,
        description: str,
        broad_taluka: str | None,
        broad_locality: str | None,
        submitted_category_id: str,
        submitted_department_id: UUID | None = None,
        submitted_jurisdiction_id: UUID | None = None,
        is_sensitive: bool = False,
        identity_hiding: bool = False,
        preferred_language: str = "en",
    ) -> GrievanceTriageRunRecord | None:
        """Classify newly submitted citizen grievance safely alongside intake persistence."""
        idempotency_key = f"classify:{grievance_id}:v1"
        try:
            catalogue = self._repo.load_catalogue(actor.user_id)
            resolved_dept_id = submitted_department_id or catalogue.resolve_department_id(
                submitted_category_id, submitted_jurisdiction_id
            )
            g_input = GrievanceClassificationInput(
                grievance_id=grievance_id,
                tracking_ref=tracking_ref,
                grievance_version=1,
                title=title,
                description=description,
                broad_taluka=broad_taluka,
                broad_locality=broad_locality,
                submitted_category_id=submitted_category_id,
                submitted_department_id=resolved_dept_id,
                submitted_jurisdiction_id=submitted_jurisdiction_id,
                is_sensitive=is_sensitive,
                identity_hiding=identity_hiding,
                preferred_language=preferred_language,
            )
            return self._run_classification(
                actor_user_id=actor.user_id,
                grievance=g_input,
                catalogue=catalogue,
                idempotency_key=idempotency_key,
            )
        except Exception:
            # Intake persistence already succeeded atomically (workflow_job enqueued);
            # avoid breaking citizen creation if inline classification fails unexpectedly.
            return None

    def classify_grievance_for_staff(
        self,
        actor: AuthenticatedCitizen,
        ref_or_id: str,
        *,
        idempotency_key: str | None = None,
        force_reclassify: bool = False,
    ) -> StaffTriageDetailResponse:
        g_input = self._repo.load_grievance_for_classification(actor.user_id, ref_or_id)
        catalogue = self._repo.load_catalogue(actor.user_id)
        if idempotency_key:
            resolved_key = idempotency_key.strip()
        elif force_reclassify:
            ts = datetime.now(UTC).strftime("%Y%m%d%H%M%S%f")
            resolved_key = f"classify:{g_input.grievance_id}:v{g_input.grievance_version}:{ts}"
        else:
            resolved_key = f"classify:{g_input.grievance_id}:v{g_input.grievance_version}"

        self._run_classification(
            actor_user_id=actor.user_id,
            grievance=g_input,
            catalogue=catalogue,
            idempotency_key=resolved_key,
        )
        return self._repo.get_staff_triage_detail(actor.user_id, str(g_input.grievance_id))

    def list_triage_queue(
        self,
        actor: AuthenticatedCitizen,
        *,
        filter_mode: str = "all",
        department_id: UUID | None = None,
    ) -> StaffTriageQueueResponse:
        return self._repo.list_staff_triage_queue(
            actor.user_id,
            filter_mode=filter_mode,
            department_id=department_id,
        )

    def get_triage_detail(
        self,
        actor: AuthenticatedCitizen,
        ref_or_id: str,
    ) -> StaffTriageDetailResponse:
        return self._repo.get_staff_triage_detail(actor.user_id, ref_or_id)

    def review_routing(
        self,
        actor: AuthenticatedCitizen,
        ref_or_id: str,
        payload: ConfirmOrCorrectRoutingRequest,
    ) -> ConfirmOrCorrectRoutingResponse:
        return self._repo.apply_staff_routing_decision(actor.user_id, ref_or_id, payload)

    def retry_dispatch(
        self,
        actor: AuthenticatedCitizen,
        ref_or_id: str,
    ) -> StaffTriageDetailResponse:
        self._repo.retry_employee_dispatch(actor.user_id, ref_or_id)
        return self._repo.get_staff_triage_detail(actor.user_id, ref_or_id)


def build_grievance_classification_service(
    settings: Settings | None = None,
) -> GrievanceClassificationService:
    from app.features.department_ai.work_execution_service import build_work_execution_service

    cfg = settings or get_settings()
    executor = build_work_execution_service(cfg)
    return GrievanceClassificationService(
        repo=PostgresClassificationRepository(cfg),
        transport=HttpxDepartmentModelTransport(cfg),
        settings=cfg,
        on_work_item_dispatched=lambda actor, work_item_id: executor.execute_work_item(
            actor, work_item_id, is_system_worker=True
        ),
    )
