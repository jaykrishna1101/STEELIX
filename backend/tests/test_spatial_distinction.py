"""Tests for PostGIS distance usage and 10-15m opposite-side incident distinction."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.core.auth import AuthenticatedCitizen
from app.domain.spatial_distinction import detect_conflicting_spatial_side
from app.features.ai_case.contracts import RelatedIncidentMatchType
from app.features.ai_case.related_incidents_service import (
    CandidateGrievanceRecord,
    RelatedIncidentsDetectRequest,
    _score_candidate,
)
from app.features.department_ai.incident_service import DepartmentIncidentMatchingService
from app.features.department_ai.knowledge_and_incident_schemas import ServerIncidentCandidate


def test_detect_conflicting_spatial_side_left_vs_right() -> None:
    assert (
        detect_conflicting_spatial_side(
            "Deep pothole on left side of Wardha Road",
            "Deep pothole on right side of Wardha Road",
        )
        == "left_vs_right"
    )
    assert (
        detect_conflicting_spatial_side(
            "Standing water near gate 1 of school",
            "Standing water near gate 2 of school",
        )
        == "distinct_gate"
    )
    assert (
        detect_conflicting_spatial_side(
            "Deep pothole on left side of Wardha Road",
            "Large pothole on left side of Wardha Road",
        )
        is None
    )


def test_related_incidents_treats_12m_left_vs_right_potholes_as_separate() -> None:
    now = datetime.now(UTC)
    src_id = str(uuid.uuid4())
    cand_id = str(uuid.uuid4())
    dept_id = str(uuid.uuid4())

    req = RelatedIncidentsDetectRequest(
        source_grievance_id=src_id,
        source_citizen_user_id=str(uuid.uuid4()),
        category_id="ROADS-POTHOLE",
        department_id=dept_id,
        broad_locality="Sitabuldi, Nagpur",
        latitude=21.145800,
        longitude=79.088200,
        title="Pothole on left side of road",
        description="Large pothole on the left side of Wardha Road near Metro station.",
        created_at=now,
    )
    # ~12.4 metres away across the road
    cand = CandidateGrievanceRecord(
        grievance_id=cand_id,
        grievance_reference="LS-2026-R1",
        citizen_user_id=str(uuid.uuid4()),
        category_id="ROADS-POTHOLE",
        department_id=dept_id,
        broad_locality="Sitabuldi, Nagpur",
        latitude=21.145900,
        longitude=79.088255,
        title="Pothole on right side of road",
        description="Deep pothole on the right side of Wardha Road near Metro station.",
        created_at=now,
    )

    suggestion = _score_candidate(req, cand)
    assert suggestion is not None
    assert suggestion.match_type == RelatedIncidentMatchType.SIMILAR_DIFFERENT_LOCATION
    assert "distinct_side_or_spot" in suggestion.matched_signals
    assert "spatial_side_conflict:left_vs_right" in suggestion.matched_signals


class _StubRepo:
    def __init__(self, src: ServerIncidentCandidate, cands: list[ServerIncidentCandidate]) -> None:
        self._src = src
        self._cands = cands

    def load_source_and_candidates(self, *_args, **_kwargs):
        return self._src, self._cands

    def upsert_grievance_embedding(self, *_args, **_kwargs) -> None:
        return None


class _StubEmbedder:
    model_name = "stub"
    model_version = "1"

    def is_configured(self) -> bool:
        return False

    def embed_text(self, _text: str):
        return None


def test_department_incident_service_uses_postgis_distance_and_keeps_opposite_sides_distinct() -> (
    None
):
    now = datetime.now(UTC)
    dept_id = uuid.uuid4()
    src = ServerIncidentCandidate(
        grievance_id=uuid.uuid4(),
        tracking_ref="LS-2026-0001",
        citizen_user_id=uuid.uuid4(),
        department_id=dept_id,
        category_id="ROADS-POTHOLE",
        status="SUBMITTED",
        priority="HIGH",
        title="Pothole on left side of road",
        description="Pothole on left side of Sitabuldi main road.",
        broad_locality="Sitabuldi, Nagpur",
        latitude=21.145800,
        longitude=79.088200,
        created_at=now,
    )
    cand = ServerIncidentCandidate(
        grievance_id=uuid.uuid4(),
        tracking_ref="LS-2026-0002",
        citizen_user_id=uuid.uuid4(),
        department_id=dept_id,
        category_id="ROADS-POTHOLE",
        status="SUBMITTED",
        priority="HIGH",
        title="Pothole on right side of road",
        description="Pothole on right side of Sitabuldi main road.",
        broad_locality="Sitabuldi, Nagpur",
        latitude=21.145900,
        longitude=79.088255,
        postgis_distance_meters=12.4,
        created_at=now,
    )

    svc = DepartmentIncidentMatchingService(
        repo=_StubRepo(src, [cand]),  # type: ignore[arg-type]
        embedder=_StubEmbedder(),  # type: ignore[arg-type]
    )
    result = svc.find_related_incidents(
        AuthenticatedCitizen(user_id=uuid.uuid4(), email="officer@nagpur.gov.in"),
        grievance_ref_or_id=str(src.grievance_id),
    )
    assert len(result.suggestions) == 1
    hit = result.suggestions[0]
    assert hit.distance_meters == 12.4
    assert hit.match_type == RelatedIncidentMatchType.SIMILAR_DIFFERENT_LOCATION
    assert "distinct_side_or_spot" in hit.matched_signals


def test_precision_coordinates_2_to_5m_is_distinct_and_sub_1m_is_duplicate() -> None:
    now = datetime.now(UTC)
    dept_id = uuid.uuid4()
    citizen_id = uuid.uuid4()

    src = ServerIncidentCandidate(
        grievance_id=uuid.uuid4(),
        tracking_ref="LS-2026-0010",
        citizen_user_id=citizen_id,
        department_id=dept_id,
        category_id="ROADS-POTHOLE",
        status="SUBMITTED",
        priority="HIGH",
        title="Pothole near Sitabuldi junction",
        description="Deep pothole near Sitabuldi metro pillar.",
        broad_locality="Sitabuldi, Nagpur",
        latitude=21.145800,
        longitude=79.088200,
        created_at=now,
    )
    cand_3m = ServerIncidentCandidate(
        grievance_id=uuid.uuid4(),
        tracking_ref="LS-2026-0011",
        citizen_user_id=citizen_id,
        department_id=dept_id,
        category_id="ROADS-POTHOLE",
        status="SUBMITTED",
        priority="HIGH",
        title="Pothole near Sitabuldi junction",
        description="Deep pothole near Sitabuldi metro pillar.",
        broad_locality="Sitabuldi, Nagpur",
        latitude=21.145827,
        longitude=79.088200,
        postgis_distance_meters=3.0,
        created_at=now,
    )
    cand_same = ServerIncidentCandidate(
        grievance_id=uuid.uuid4(),
        tracking_ref="LS-2026-0012",
        citizen_user_id=citizen_id,
        department_id=dept_id,
        category_id="ROADS-POTHOLE",
        status="SUBMITTED",
        priority="HIGH",
        title="Pothole near Sitabuldi junction",
        description="Deep pothole near Sitabuldi metro pillar.",
        broad_locality="Sitabuldi, Nagpur",
        latitude=21.145800,
        longitude=79.088200,
        postgis_distance_meters=0.2,
        created_at=now,
    )

    svc = DepartmentIncidentMatchingService(
        repo=_StubRepo(src, [cand_3m, cand_same]),  # type: ignore[arg-type]
        embedder=_StubEmbedder(),  # type: ignore[arg-type]
    )
    result = svc.find_related_incidents(
        AuthenticatedCitizen(user_id=uuid.uuid4(), email="officer@nagpur.gov.in"),
        grievance_ref_or_id=str(src.grievance_id),
    )
    by_ref = {s.target_tracking_ref: s for s in result.suggestions}
    assert by_ref["LS-2026-0011"].match_type == RelatedIncidentMatchType.SIMILAR_DIFFERENT_LOCATION
    assert "distinct_coordinates_1m_plus" in by_ref["LS-2026-0011"].matched_signals
    assert by_ref["LS-2026-0012"].match_type == RelatedIncidentMatchType.SAME_CITIZEN_DUPLICATE
    assert "exact_coordinate_match" in by_ref["LS-2026-0012"].matched_signals
