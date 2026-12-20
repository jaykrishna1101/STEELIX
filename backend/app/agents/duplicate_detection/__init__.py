"""Duplicate & spatial incident distinction agent facade (PostGIS + side-of-road)."""

from app.domain.spatial_distinction import detect_conflicting_spatial_side
from app.features.ai_case.related_incidents_service import (
    CandidateGrievanceRecord,
    RelatedIncidentsDetectRequest,
    detect_related_incidents_for_actor,
)
from app.features.department_ai.incident_service import DepartmentIncidentMatchingService

__all__ = [
    "CandidateGrievanceRecord",
    "DepartmentIncidentMatchingService",
    "RelatedIncidentsDetectRequest",
    "detect_conflicting_spatial_side",
    "detect_related_incidents_for_actor",
]
