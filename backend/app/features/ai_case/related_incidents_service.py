"""B05: Duplicate and Related-Incident Detection Service."""

from __future__ import annotations

import math
import uuid
from datetime import datetime
from typing import Any

from fastapi import HTTPException, status
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.domain.spatial_distinction import detect_conflicting_spatial_side
from app.features.ai_case.contracts import (
    CaseDomainToolName,
    RelatedIncidentDetectionResult,
    RelatedIncidentMatchType,
    RelatedIncidentSuggestion,
)
from app.features.ai_case.runtime import (
    ActorScope,
    CaseExecutionContext,
    CaseIntelligenceOrchestrator,
    RegisteredTool,
)
from app.features.officer_dashboard.schemas import StaffScopeItem


class CandidateGrievanceRecord(BaseModel):
    """Structured candidate grievance metadata for B05 comparison."""

    grievance_id: str = Field(..., min_length=1, max_length=128)
    grievance_reference: str = Field(..., min_length=1, max_length=64)
    citizen_user_id: str = Field(..., min_length=1, max_length=128)
    category_id: str | None = Field(default=None, max_length=64)
    title: str = Field(..., min_length=1, max_length=200)
    description: str = Field(..., min_length=1, max_length=5000)
    broad_locality: str | None = Field(default=None, max_length=120)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    created_at: datetime | None = None


class RelatedIncidentsDetectRequest(BaseModel):
    """Input payload for B05 duplicate and related-incident detection."""

    source_grievance_id: str = Field(..., min_length=1, max_length=128)
    source_citizen_user_id: str = Field(..., min_length=1, max_length=128)
    category_id: str | None = Field(default=None, max_length=64)
    title: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=5, max_length=5000)
    broad_locality: str | None = Field(default=None, max_length=120)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    created_at: datetime | None = None
    candidates: list[CandidateGrievanceRecord] = Field(default_factory=list)


def _tokenize(text: str) -> set[str]:
    cleaned = "".join(ch.lower() if ch.isalnum() else " " for ch in text)
    return {tok for tok in cleaned.split() if len(tok) > 2}


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _score_candidate(
    req: RelatedIncidentsDetectRequest,
    cand: CandidateGrievanceRecord,
) -> RelatedIncidentSuggestion | None:
    if cand.grievance_id == req.source_grievance_id:
        return None

    src_tokens = _tokenize(f"{req.title} {req.description}")
    cand_tokens = _tokenize(f"{cand.title} {cand.description}")
    union = src_tokens | cand_tokens
    text_sim = (len(src_tokens & cand_tokens) / len(union)) if union else 0.0

    signals: list[str] = []
    score = text_sim * 0.50
    if text_sim >= 0.25:
        signals.append("semantic_text_overlap")

    same_category = bool(
        req.category_id and cand.category_id and req.category_id == cand.category_id
    )
    if same_category:
        score += 0.20
        signals.append("category_match")

    same_locality = bool(
        req.broad_locality
        and cand.broad_locality
        and req.broad_locality.strip().lower() == cand.broad_locality.strip().lower()
    )
    if same_locality:
        score += 0.15
        signals.append("locality_match")

    geo_close = False
    geo_far = False
    exact_same_coords = False
    distinct_coords = False
    dist_m: float | None = None
    if (
        req.latitude is not None
        and req.longitude is not None
        and cand.latitude is not None
        and cand.longitude is not None
    ):
        dist_m = round(
            _haversine_meters(req.latitude, req.longitude, cand.latitude, cand.longitude), 2
        )
        if dist_m < 1.0:
            exact_same_coords = True
            geo_close = True
            score += 0.25
            signals.append("exact_coordinate_match")
        elif dist_m <= 250.0:
            distinct_coords = True
            geo_close = True
            score += 0.15
            signals.append("distinct_coordinates_1m_plus")
            signals.append("geo_proximity_250m")
        elif dist_m > 1500.0:
            distinct_coords = True
            geo_far = True
        else:
            distinct_coords = True

    same_day = False
    if req.created_at and cand.created_at:
        diff_hours = abs((req.created_at - cand.created_at).total_seconds()) / 3600.0
        if diff_hours <= 48.0:
            same_day = True
            score += 0.05
            signals.append("temporal_proximity_48h")

    clamped = min(round(score, 2), 0.99)
    if clamped < 0.35:
        return None

    side_conflict = detect_conflicting_spatial_side(
        f"{req.title} {req.description}",
        f"{cand.title} {cand.description}",
    )
    if geo_close and side_conflict is not None:
        signals.append("distinct_side_or_spot")
        signals.append(f"spatial_side_conflict:{side_conflict}")

    same_citizen = req.source_citizen_user_id == cand.citizen_user_id
    if geo_close and side_conflict is not None:
        match_type = RelatedIncidentMatchType.SIMILAR_DIFFERENT_LOCATION
        explanation = (
            f"Nearby coordinates ({dist_m} m apart) have distinct directional/side-of-road "
            f"markers ({side_conflict}); treat as separate incidents and preserve both "
            "citizen references."
        )
    elif distinct_coords:
        match_type = RelatedIncidentMatchType.SIMILAR_DIFFERENT_LOCATION
        explanation = (
            f"Distinct coordinates ({dist_m} m apart, >= 1 m); treat as a separate grievance "
            "rather than a duplicate."
        )
    elif same_citizen and clamped >= 0.55 and (exact_same_coords or dist_m is None):
        match_type = RelatedIncidentMatchType.SAME_CITIZEN_DUPLICATE
        explanation = (
            "Likely duplicate submission by the same citizen with matching coordinates "
            "and overlapping description/category."
        )
    elif (
        (exact_same_coords or (dist_m is None and same_locality))
        and not geo_far
        and (same_day or clamped >= 0.55)
    ):
        match_type = RelatedIncidentMatchType.MULTI_CITIZEN_SAME_INCIDENT
        explanation = (
            "Multiple reports near the same location/time suggest the same civic incident; "
            "preserve both citizen references."
        )
    elif geo_far or (not same_locality and text_sim >= 0.25):
        match_type = RelatedIncidentMatchType.SIMILAR_DIFFERENT_LOCATION
        explanation = "Similar issue characteristics reported in a different location."
    else:
        match_type = RelatedIncidentMatchType.RECURRING_ROOT_CAUSE
        explanation = "Recurring issue in the same category/locality that may share a root cause."

    return RelatedIncidentSuggestion(
        target_grievance_id=cand.grievance_id,
        target_reference=cand.grievance_reference,
        match_type=match_type,
        similarity_score=clamped,
        matched_signals=signals,
        explanation=explanation,
    )


def _handle_detect_related_incidents(
    inp: BaseModel,
    _context: CaseExecutionContext,
    _orchestrator: CaseIntelligenceOrchestrator,
) -> RelatedIncidentDetectionResult:
    req = RelatedIncidentsDetectRequest.model_validate(inp)
    suggestions: list[RelatedIncidentSuggestion] = []
    for cand in req.candidates:
        scored = _score_candidate(req, cand)
        if scored is not None:
            suggestions.append(scored)

    suggestions.sort(key=lambda item: item.similarity_score, reverse=True)
    return RelatedIncidentDetectionResult(
        source_grievance_id=req.source_grievance_id,
        suggestions=suggestions,
        preserve_individual_references=True,
        auto_merged=False,
    )


def ensure_b05_tool_registered(orchestrator: CaseIntelligenceOrchestrator) -> None:
    """Idempotently register B05 detect_related_incidents tool."""
    try:
        orchestrator.registry.get(CaseDomainToolName.DETECT_RELATED_INCIDENTS)
    except HTTPException:
        orchestrator.registry.register(
            RegisteredTool(
                name=CaseDomainToolName.DETECT_RELATED_INCIDENTS,
                allowed_scopes=frozenset(
                    {ActorScope.CITIZEN, ActorScope.OFFICER, ActorScope.SUPERVISOR}
                ),
                input_schema=RelatedIncidentsDetectRequest,
                output_schema=RelatedIncidentDetectionResult,
                handler=lambda inp, ctx: _handle_detect_related_incidents(inp, ctx, orchestrator),
                description=(
                    "Detect duplicate/related incidents without merging or deleting records."
                ),
            )
        )


def authorize_related_incidents_context(
    actor_user_id: uuid.UUID,
    req: RelatedIncidentsDetectRequest,
    settings: Settings,
) -> CaseExecutionContext:
    """Verify authoritative DB ownership or staff scope for source and every candidate grievance."""
    all_refs = [req.source_grievance_id.strip(), *(c.grievance_id.strip() for c in req.candidates)]
    text_ids = list({ref for ref in all_refs if ref})
    upper_refs = list({ref.upper() for ref in all_refs if ref})

    with open_rls_transaction(actor_user_id, settings=settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    sa.id,
                    sa.role,
                    sa.department_id,
                    d.source_department_id,
                    d.department_name,
                    sa.jurisdiction_id,
                    j.name,
                    sa.is_active
                FROM app.staff_assignments sa
                LEFT JOIN app.departments d ON d.id = sa.department_id
                LEFT JOIN app.jurisdictions j ON j.id = sa.jurisdiction_id
                WHERE sa.user_id = %s
                  AND sa.is_active = true
                  AND sa.role IN ('officer', 'supervisor', 'admin')
                ORDER BY sa.created_at ASC
                """,
                (actor_user_id,),
            )
            staff_rows = cur.fetchall()
            scopes = [
                StaffScopeItem(
                    assignment_id=r[0],
                    role=r[1],
                    department_id=r[2],
                    department_code=r[3],
                    department_name=r[4],
                    jurisdiction_id=r[5],
                    jurisdiction_name=r[6],
                    is_active=bool(r[7]),
                )
                for r in staff_rows
            ]

            cur.execute(
                """
                SELECT
                    g.id,
                    g.tracking_ref,
                    g.citizen_user_id,
                    g.department_id,
                    g.jurisdiction_id,
                    g.is_sensitive,
                    g.assigned_officer_id
                FROM app.grievances g
                WHERE (g.id::text = ANY(%s) OR UPPER(g.tracking_ref) = ANY(%s))
                  AND g.deleted_at IS NULL
                """,
                (text_ids, upper_refs),
            )
            grievance_rows = cur.fetchall()

    by_key: dict[str, tuple[Any, ...]] = {}
    for row in grievance_rows:
        by_key[str(row[0]).lower()] = row
        if row[1]:
            by_key[str(row[1]).strip().upper()] = row

    if not scopes:
        derived_scope = ActorScope.CITIZEN
    else:
        prio = {"admin": 3, "supervisor": 2, "officer": 1}
        best_role = max(scopes, key=lambda item: prio.get(item.role, 0)).role
        derived_scope = (
            ActorScope.SUPERVISOR if best_role in {"supervisor", "admin"} else ActorScope.OFFICER
        )
    is_admin_global = any(s.role == "admin" and s.department_id is None for s in scopes)

    def _lookup_and_verify(ref: str, claimed_citizen_id: str) -> None:
        cleaned = ref.strip()
        row = by_key.get(cleaned.lower()) or by_key.get(cleaned.upper())
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="One or more grievance identifiers are outside your authorized scope.",
            )
        _gid, _tref, db_cit_id, db_dept_id, db_jur_id, is_sens, assigned_officer = row
        if str(db_cit_id) != claimed_citizen_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Claimed complainant identity does not match authoritative record.",
            )
        if derived_scope == ActorScope.CITIZEN:
            if str(db_cit_id) != str(actor_user_id):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Citizen may only evaluate related incidents on their own grievances.",
                )
            return

        if not is_admin_global:
            in_scope = any(
                s.department_id == db_dept_id
                and (s.jurisdiction_id is None or s.jurisdiction_id == db_jur_id)
                for s in scopes
            )
            if not in_scope:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Grievance candidate is outside your department or jurisdiction scope.",
                )
            if bool(is_sens):
                if derived_scope == ActorScope.OFFICER and str(assigned_officer or "") != str(
                    actor_user_id
                ):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Sensitive grievance candidate requires assigned officer access.",
                    )
                if derived_scope == ActorScope.SUPERVISOR:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Sensitive grievance candidate restricted from supervisor scope.",
                    )

    _lookup_and_verify(req.source_grievance_id, req.source_citizen_user_id)
    for cand in req.candidates:
        _lookup_and_verify(cand.grievance_id, cand.citizen_user_id)

    return CaseExecutionContext(actor_user_id=str(actor_user_id), actor_scope=derived_scope)


def detect_related_incidents_for_actor(
    orchestrator: CaseIntelligenceOrchestrator,
    req: RelatedIncidentsDetectRequest,
    context: CaseExecutionContext,
) -> RelatedIncidentDetectionResult:
    ensure_b05_tool_registered(orchestrator)
    res = orchestrator.invoke_tool(
        CaseDomainToolName.DETECT_RELATED_INCIDENTS,
        req.model_dump(),
        context,
        untrusted_text_fields=("title", "description"),
    )
    return RelatedIncidentDetectionResult.model_validate(res)
