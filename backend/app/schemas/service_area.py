"""Pydantic schemas for G9 Department Service-Area Visualisation."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

AvailabilityStatus = Literal[
    "VERIFIED_AVAILABLE",
    "UNAVAILABLE_SYNTHETIC_UNIFORM_MAPPING",
    "UNAVAILABLE_MISSING_POLYGON",
    "UNAVAILABLE_NO_COVERAGE",
]

VerificationStatus = Literal[
    "VERIFIED",
    "UNVERIFIED_SYNTHETIC_UNIFORM",
    "UNAVAILABLE",
]


class DepartmentCatalogItem(BaseModel):
    """Public/authenticated catalog entry for a LokSuno department."""

    id: UUID
    source_department_id: str
    department_name: str
    service_scope: str
    jurisdiction_type: str


class ServiceAreaProvenance(BaseModel):
    """Explicit data provenance and limitation metadata for service-area coverage."""

    source_label: str
    is_authoritative: bool
    is_synthetic_uniform_mapping: bool
    osm_reference_only_disclaimer: str
    notes: str


class DepartmentServiceAreaFeature(BaseModel):
    """Single verified service-area polygon feature scoped to a department."""

    id: UUID
    department_id: UUID
    department_name: str
    jurisdiction_id: UUID
    jurisdiction_code: str
    jurisdiction_name: str
    jurisdiction_level: str
    coverage_source: str
    verification_status: VerificationStatus
    verified_at: datetime | None = None
    highlighted: bool = True
    geometry: dict[str, Any]


class ServiceAreaLegendItem(BaseModel):
    """Legend entry for the service-area map overlay."""

    id: str
    label: str
    color: str
    style: Literal["solid", "dashed", "muted"]


class DepartmentServiceAreasResponse(BaseModel):
    """Complete G9 response for a selected department's service-area coverage."""

    department: DepartmentCatalogItem
    jurisdiction_id: UUID | None = None
    coverage_available: bool
    availability_status: AvailabilityStatus
    verification_status: VerificationStatus
    unavailable_reason: str | None = None
    source_provenance: ServiceAreaProvenance
    features: list[DepartmentServiceAreaFeature] = Field(default_factory=list)
    legend: list[ServiceAreaLegendItem] = Field(default_factory=list)
