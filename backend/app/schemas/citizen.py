"""Pydantic v2 request/response DTOs and status mapping for LokSuno Phase 1."""

from __future__ import annotations

import math
import re
import uuid
from datetime import date, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

LanguageCode = Literal["en", "hi", "mr"]
GrievanceFilterGroup = Literal["all", "under_review", "in_progress", "resolved", "closed"]
IncidentDurationCode = Literal[
    "today_new",
    "days_1_7",
    "weeks_1_4",
    "months_1_6",
    "months_6_plus",
    "ongoing",
    "unknown",
]

_IST_TZ = ZoneInfo("Asia/Kolkata")
_PHONE_CLEAN_RE = re.compile(r"[\s\-\(\)\.]+")
_PHONE_VALID_RE = re.compile(r"^\+?[1-9][0-9]{9,14}$")
_POSTAL_CODE_RE = re.compile(r"^[1-9][0-9]{5}$")


def normalize_contact_phone(value: str | None) -> str | None:
    """Normalize and validate an optional citizen contact phone number."""
    if value is None:
        return None
    cleaned = _PHONE_CLEAN_RE.sub("", value.strip())
    if not cleaned:
        return None
    if not _PHONE_VALID_RE.match(cleaned):
        raise ValueError(
            "Contact phone must contain 10 to 15 digits (optional leading +) "
            "and cannot start with 0."
        )
    return cleaned


def normalize_postal_code(value: str | None) -> str | None:
    """Normalize and validate an optional 6-digit Indian PIN code string."""
    if value is None:
        return None
    cleaned = re.sub(r"\s+", "", value.strip())
    if not cleaned:
        return None
    if not _POSTAL_CODE_RE.match(cleaned):
        raise ValueError("Postal code must be a valid 6-digit PIN code.")
    return cleaned


def normalize_optional_text(value: str | None, *, max_length: int, field_label: str) -> str | None:
    """Trim optional UTF-8 text (preserving Marathi/Hindi/English) or return None when blank."""
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > max_length:
        raise ValueError(f"{field_label} must not exceed {max_length} characters.")
    return cleaned


def validate_incident_date(value: date | None) -> date | None:
    """Validate optional incident date against reasonable bounds and IST current date."""
    if value is None:
        return None
    if value < date(1950, 1, 1):
        raise ValueError("Incident date cannot be earlier than 1950-01-01.")
    today_ist = datetime.now(_IST_TZ).date()
    if value > today_ist:
        raise ValueError("Incident date cannot be in the future.")
    return value


CANONICAL_STATUS_LABELS: dict[str, str] = {
    "DRAFT": "Draft",
    "SUBMITTED": "Submitted",
    "TRIAGE_PENDING": "Under Review",
    "NEEDS_CLARIFICATION": "Needs Clarification",
    "ASSIGNED": "Assigned",
    "IN_PROGRESS": "In Progress",
    "RESOLUTION_PENDING_REVIEW": "Resolution Pending Review",
    "RESOLVED": "Resolved",
    "REOPENED": "Reopened",
    "CLOSED": "Closed",
}

CANONICAL_STATUS_FILTER_GROUP: dict[
    str, Literal["under_review", "in_progress", "resolved", "closed"]
] = {
    "DRAFT": "under_review",
    "SUBMITTED": "under_review",
    "TRIAGE_PENDING": "under_review",
    "NEEDS_CLARIFICATION": "under_review",
    "ASSIGNED": "under_review",
    "IN_PROGRESS": "in_progress",
    "RESOLUTION_PENDING_REVIEW": "in_progress",
    "RESOLVED": "resolved",
    "REOPENED": "under_review",
    "CLOSED": "closed",
}


def status_to_label(canonical_status: str) -> str:
    """Map canonical PostgreSQL grievance status to citizen-facing label."""
    if canonical_status not in CANONICAL_STATUS_LABELS:
        raise ValueError(f"Unrecognized canonical status: {canonical_status}")
    return CANONICAL_STATUS_LABELS[canonical_status]


def status_to_filter_group(canonical_status: str) -> str:
    """Map canonical PostgreSQL status to citizen list filter bucket."""
    return CANONICAL_STATUS_FILTER_GROUP.get(canonical_status, "under_review")


class CitizenProfileResponse(BaseModel):
    """Citizen profile projected strictly for the authenticated user."""

    id: uuid.UUID
    email: str | None
    display_name: str | None
    preferred_language: LanguageCode
    profile_complete: bool
    account_role: Literal["citizen"] = "citizen"
    contact_phone: str | None = None
    home_jurisdiction_id: uuid.UUID | None = None
    home_taluka_name: str | None = None
    home_locality: str | None = None
    home_postal_code: str | None = None
    home_district_name: str = "Nagpur"
    home_state_name: str = "Maharashtra"
    created_at: datetime | None = None
    updated_at: datetime | None = None


class UpdateCitizenProfileRequest(BaseModel):
    """Permitted citizen-editable profile fields (role and email are forbidden)."""

    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(..., min_length=2, max_length=120)
    preferred_language: LanguageCode = "en"
    contact_phone: str | None = None
    home_jurisdiction_id: uuid.UUID | None = None
    home_locality: str | None = None
    home_postal_code: str | None = None

    @field_validator("display_name")
    @classmethod
    def _clean_display_name(cls, value: str) -> str:
        cleaned = " ".join(value.split()).strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must contain at least 2 characters.")
        return cleaned

    @field_validator("contact_phone", mode="before")
    @classmethod
    def _clean_contact_phone(cls, value: str | None) -> str | None:
        return normalize_contact_phone(value)

    @field_validator("home_locality", mode="before")
    @classmethod
    def _clean_home_locality(cls, value: str | None) -> str | None:
        return normalize_optional_text(value, max_length=200, field_label="Home locality")

    @field_validator("home_postal_code", mode="before")
    @classmethod
    def _clean_home_postal_code(cls, value: str | None) -> str | None:
        return normalize_postal_code(value)


class CategoryMasterItem(BaseModel):
    """Approved category, subcategory, and authoritative department/SLA policy."""

    category_id: str
    category_name: str
    subcategory: str
    responsible_department_id: uuid.UUID
    responsible_department_code: str
    responsible_department_name: str
    sla_days: int
    default_priority: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    sensitive: bool
    identity_hiding: bool


class JurisdictionItem(BaseModel):
    """Approved district/taluka jurisdiction entry."""

    id: uuid.UUID
    jurisdiction_code: str
    name: str
    jurisdiction_level: str


class GrievanceLocationInput(BaseModel):
    """Citizen-confirmed coordinate point payload (EPSG:4326 WGS84) with honest provenance."""

    model_config = ConfigDict(extra="forbid")

    latitude: float
    longitude: float
    accuracy_metres: float | None = Field(default=None, ge=0.0, le=100_000.0)
    location_source: Literal[
        "BROWSER_GPS_CONFIRMED",
        "GEOCODED_SEARCH_CONFIRMED",
        "MANUAL_MAP_PIN_CONFIRMED",
    ] = "BROWSER_GPS_CONFIRMED"
    consent_granted: bool
    confirmed_by_citizen: bool
    captured_at: datetime | None = None

    @field_validator("latitude")
    @classmethod
    def _validate_latitude(cls, value: float) -> float:
        if not math.isfinite(value) or value < -90.0 or value > 90.0:
            raise ValueError("Latitude must be a finite number between -90 and 90.")
        # Adapted from FixMyStreet Utils::truncate_coordinate (6 decimals < 1m precision)
        return round(float(value), 6)

    @field_validator("longitude")
    @classmethod
    def _validate_longitude(cls, value: float) -> float:
        if not math.isfinite(value) or value < -180.0 or value > 180.0:
            raise ValueError("Longitude must be a finite number between -180 and 180.")
        return round(float(value), 6)

    @field_validator("accuracy_metres")
    @classmethod
    def _validate_accuracy(cls, value: float | None) -> float | None:
        if value is not None and (not math.isfinite(value) or value < 0.0):
            raise ValueError("Accuracy must be a finite non-negative number in metres.")
        return round(float(value), 2) if value is not None else None

    @model_validator(mode="after")
    def _require_explicit_consent_and_confirmation(self) -> GrievanceLocationInput:
        if not self.confirmed_by_citizen:
            raise ValueError("Citizen confirmation of the selected map pin is required.")
        if self.location_source == "BROWSER_GPS_CONFIRMED" and not self.consent_granted:
            raise ValueError("Explicit citizen GPS consent is required before saving coordinates.")
        return self


class CreateGrievanceRequest(BaseModel):
    """Strict manual grievance intake payload (policy, department & user_id forbidden)."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=5, max_length=200)
    category_id: str = Field(..., min_length=2, max_length=32)
    subcategory: str = Field(..., min_length=2, max_length=160)
    description: str = Field(..., min_length=15, max_length=5000)
    jurisdiction_id: uuid.UUID
    locality: str = Field(..., min_length=2, max_length=200)
    location: GrievanceLocationInput | None = None
    incident_date: date | None = None
    incident_duration: IncidentDurationCode | None = None
    reference_number: str | None = None
    desired_outcome: str | None = None

    @field_validator("incident_date")
    @classmethod
    def _check_incident_date(cls, value: date | None) -> date | None:
        return validate_incident_date(value)

    @field_validator("reference_number", mode="before")
    @classmethod
    def _clean_reference_number(cls, value: str | None) -> str | None:
        return normalize_optional_text(value, max_length=100, field_label="Reference number")

    @field_validator("desired_outcome", mode="before")
    @classmethod
    def _clean_desired_outcome(cls, value: str | None) -> str | None:
        return normalize_optional_text(value, max_length=500, field_label="Desired outcome")

    @field_validator("title", "subcategory", "locality")
    @classmethod
    def _clean_single_line(cls, value: str) -> str:
        cleaned = " ".join(value.split()).strip()
        if len(cleaned) < 2:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 15:
            raise ValueError("Complaint description must be at least 15 characters.")
        return cleaned


class GrievanceSummaryCounts(BaseModel):
    """Live database counts grouped by canonical status buckets."""

    total: int
    under_review: int
    in_progress: int
    resolved: int
    closed: int


class GrievanceListItem(BaseModel):
    """Citizen-owned grievance card/row DTO."""

    id: uuid.UUID
    tracking_ref: str
    title: str
    category_id: str
    category_name: str
    subcategory: str
    department_name: str
    taluka_name: str
    locality: str
    canonical_status: str
    status_label: str
    status_group: str
    is_sensitive: bool
    sla_days: int
    sla_due_at: datetime | None
    created_at: datetime
    updated_at: datetime


class GrievanceListResponse(BaseModel):
    """Paginated/filtered citizen grievance list + genuine counts."""

    counts: GrievanceSummaryCounts
    items: list[GrievanceListItem]


class GrievanceStatusHistoryItem(BaseModel):
    """Chronological grievance status transition entry."""

    id: uuid.UUID
    from_status: str | None
    to_status: str
    to_status_label: str
    actor_kind: str
    reason_code: str
    safe_note: str | None
    created_at: datetime


class GrievanceAttachmentItem(BaseModel):
    """Verified evidence attachment metadata stored alongside private Storage objects."""

    id: uuid.UUID
    grievance_id: uuid.UUID
    original_filename: str
    verified_mime_type: str
    file_size_bytes: int
    sha256: str
    scan_status: Literal["QUARANTINED", "CLEAN", "REJECTED", "SCAN_UNAVAILABLE"]
    visibility: Literal["OWNER_ONLY", "CASE_RESTRICTED"]
    exif_stripped: bool = False
    created_at: datetime


class EvidenceSignedUrlResponse(BaseModel):
    """Short-lived authorized download/preview URL response (no public bucket URLs)."""

    attachment_id: uuid.UUID
    signed_url: str
    expires_in_seconds: int
    filename: str
    verified_mime_type: str


class GrievanceLocationDetail(BaseModel):
    """Owner/assigned-officer restricted location metadata for a grievance."""

    location_source: Literal[
        "BROWSER_GPS_CONFIRMED",
        "GEOCODED_SEARCH_CONFIRMED",
        "MANUAL_MAP_PIN_CONFIRMED",
        "LOCALITY_FALLBACK",
        "UNKNOWN",
    ]
    latitude: float | None = None
    longitude: float | None = None
    accuracy_metres: float | None = None
    captured_at: datetime | None = None
    confirmed_by_citizen_at: datetime | None = None


class GrievanceDetailResponse(BaseModel):
    """Full citizen-owned grievance projection with status timeline."""

    id: uuid.UUID
    tracking_ref: str
    title: str
    description: str
    category_id: str
    category_name: str
    subcategory: str
    department_name: str
    taluka_name: str
    locality: str
    canonical_status: str
    status_label: str
    priority: str
    is_sensitive: bool
    identity_hiding: bool
    sla_days: int
    sla_due_at: datetime | None
    created_at: datetime
    updated_at: datetime
    status_history: list[GrievanceStatusHistoryItem]
    attachments: list[GrievanceAttachmentItem] = Field(default_factory=list)
    location: GrievanceLocationDetail | None = None
    incident_date: date | None = None
    incident_duration: IncidentDurationCode | None = None
    reference_number: str | None = None
    desired_outcome: str | None = None
    model_config = ConfigDict(from_attributes=True) if False else None


class CitizenOutstandingWorkItem(BaseModel):
    """Citizen-safe summary of a pending or completed department work item."""

    item_id: str
    department_name: str
    work_summary: str
    status: Literal["pending", "in_progress", "awaiting_review", "completed", "blocked"]
    priority: str | None = None
    updated_at: datetime | None = None


class CitizenDepartmentHandoffItem(BaseModel):
    """Citizen-visible department ownership / status progression entry."""

    department_name: str
    status_label: str
    canonical_status: str
    changed_at: datetime


class CitizenOutstandingWorkResponse(BaseModel):
    """Citizen-visible outstanding work, department ownership chain, and closure status."""

    grievance_id: uuid.UUID
    tracking_ref: str
    current_status: str
    status_label: str
    current_department_name: str
    ownership_status: Literal[
        "assigned",
        "pending_assignment",
        "resolved_pending_confirmation",
        "disputed_under_review",
        "closed",
    ]
    closure_disputable: bool
    resolution_evidence_count: int = 0
    dispute_evidence_count: int = 0
    open_disputes_count: int = 0
    outstanding_items: list[CitizenOutstandingWorkItem] = Field(default_factory=list)
    department_handoffs: list[CitizenDepartmentHandoffItem] = Field(default_factory=list)
    summary_message: str


class MapGrievanceMarkerItem(BaseModel):
    """Citizen-owned non-sensitive confirmed GPS marker for map overlay."""

    id: uuid.UUID
    tracking_ref: str
    title: str
    category_id: str
    category_name: str
    canonical_status: str
    status_label: str
    latitude: float
    longitude: float
    accuracy_metres: float | None = None
    created_at: datetime


class MapBoundaryFeatureItem(BaseModel):
    """Verified administrative boundary GeoJSON polygon from PostgreSQL/PostGIS."""

    id: uuid.UUID
    code: str
    name: str
    geometry: dict[str, Any]


class MapLayerMetadata(BaseModel):
    """Server-reported availability metadata for configurable GIS layers."""

    id: Literal[
        "my_submitted_grievances",
        "grievance_clusters",
        "grievance_heatmap",
        "shared_grievance_heatmap",
        "taluka_boundaries",
        "department_service_areas",
    ]
    available: bool
    unavailable_reason: str | None = None
    feature_count: int = 0


class CitizenMapLayersResponse(BaseModel):
    """Privacy-scoped overlay layers payload for the authenticated citizen."""

    layers: list[MapLayerMetadata]
    my_grievances: list[MapGrievanceMarkerItem]
    taluka_boundaries: list[MapBoundaryFeatureItem]
    department_service_areas: list[MapBoundaryFeatureItem]


class HeatmapCellItem(BaseModel):
    """Server-aggregated EPSG:4326 spatial grid cell count (no raw grievance IDs)."""

    cell_lat: float
    cell_lng: float
    count: int
    intensity: float


class CitizenHeatmapResponse(BaseModel):
    """Privacy-preserving server-aggregated grievance density heatmap response."""

    available: bool
    unavailable_reason: str | None = None
    scope: Literal["citizen_own", "cross_citizen_restricted"] = "citizen_own"
    grid_size_deg: float
    min_cell_threshold: int
    total_eligible_records: int
    suppressed_records: int
    max_cell_count: int
    cells: list[HeatmapCellItem]
    shared_heatmap_available: bool = False
    shared_heatmap_unavailable_reason: str = "CROSS_CITIZEN_AGGREGATION_NOT_AUTHORISED"


ALLOWED_RADIUS_SEARCH_PRESETS: tuple[int, ...] = (250, 500, 1000, 2000, 5000)


class RadiusSearchGrievanceItem(BaseModel):
    """Citizen-owned confirmed GPS grievance returned within a radius query."""

    id: uuid.UUID
    tracking_ref: str
    title: str
    category_id: str
    category_name: str
    subcategory: str
    canonical_status: str
    status_label: str
    created_at: datetime
    distance_metres: float
    latitude: float
    longitude: float


class RadiusSearchResponse(BaseModel):
    """Paginated citizen-scoped PostGIS ST_DWithin radius search payload."""

    center_lat: float
    center_lng: float
    radius_metres: int
    total_count: int
    page: int
    page_size: int
    has_more: bool
    items: list[RadiusSearchGrievanceItem]


class GeoJsonPolygonGeometry(BaseModel):
    """Strict WGS84 GeoJSON Polygon geometry submitted for temporary area search."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["Polygon"]
    coordinates: list[list[list[float]]]

    @field_validator("coordinates")
    @classmethod
    def _validate_ring_structure(cls, value: list[list[list[float]]]) -> list[list[list[float]]]:
        if len(value) != 1:
            raise ValueError("Polygon geometry must contain exactly one outer linear ring.")
        ring = value[0]
        if len(ring) < 4:
            raise ValueError("Polygon outer ring must have at least 4 coordinate pairs.")
        if len(ring) > 500:
            raise ValueError("Polygon outer ring exceeds maximum structural vertex ceiling.")

        cleaned_ring: list[list[float]] = []
        for coord in ring:
            if len(coord) != 2:
                raise ValueError("Each GeoJSON vertex must be a [longitude, latitude] pair.")
            lng, lat = coord[0], coord[1]
            if not (math.isfinite(lng) and math.isfinite(lat)):
                raise ValueError("Polygon coordinates must contain only finite numbers.")
            if lng < -180.0 or lng > 180.0:
                raise ValueError("Polygon longitude must be between -180 and 180.")
            if lat < -90.0 or lat > 90.0:
                raise ValueError("Polygon latitude must be between -90 and 90.")
            cleaned_ring.append([round(float(lng), 6), round(float(lat), 6)])

        first_lng, first_lat = cleaned_ring[0]
        last_lng, last_lat = cleaned_ring[-1]
        if abs(first_lng - last_lng) > 1e-6 or abs(first_lat - last_lat) > 1e-6:
            raise ValueError("Polygon outer ring must be closed (first and last vertices match).")
        cleaned_ring[-1] = [first_lng, first_lat]
        return [cleaned_ring]


class AreaSearchRequest(BaseModel):
    """Temporary citizen-drawn polygon or rectangle area search payload."""

    model_config = ConfigDict(extra="forbid")

    geometry: GeoJsonPolygonGeometry
    shape_kind: Literal["polygon", "rectangle"] = "polygon"
    page: int = Field(default=1, ge=1, le=100)
    page_size: int = Field(default=20, ge=1, le=50)


class AreaSearchGrievanceItem(BaseModel):
    """Distance-independent citizen-owned grievance inside a selected area."""

    id: uuid.UUID
    tracking_ref: str
    title: str
    category_id: str
    category_name: str
    subcategory: str
    canonical_status: str
    status_label: str
    created_at: datetime
    latitude: float
    longitude: float


class AreaSearchResponse(BaseModel):
    """Paginated citizen-scoped PostGIS ST_Covers area search payload."""

    shape_kind: Literal["polygon", "rectangle"]
    vertex_count: int
    area_sq_km: float
    total_count: int
    page: int
    page_size: int
    has_more: bool
    items: list[AreaSearchGrievanceItem]


class GeocodingResultItem(BaseModel):
    """Provider-neutral normalized geocoding match (WGS84 / EPSG:4326)."""

    provider: str
    display_address: str
    locality_hint: str | None = None
    latitude: float
    longitude: float
    bounding_box: list[float] | None = None
    place_type: str | None = None
    importance: float | None = None


class ForwardGeocodeResponse(BaseModel):
    """Normalized forward geocoding response for explicit citizen queries."""

    provider: str
    query: str
    cached: bool = False
    results: list[GeocodingResultItem]


class ReverseGeocodeResponse(BaseModel):
    """Normalized reverse geocoding suggestion for a selected map coordinate."""

    provider: str
    latitude: float
    longitude: float
    cached: bool = False
    found: bool = False
    result: GeocodingResultItem | None = None
    disclaimer: str
    model_config = ConfigDict(from_attributes=True) if False else None
