"""Pydantic contracts for Phase 6 Department Knowledge RAG & Server-Side Incident Matching."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.features.ai_case.contracts import RelatedIncidentMatchType
from app.features.department_ai.cnn_image_evaluator import CnnEvaluationReport

KnowledgeSourceType = Literal["procedure", "policy", "circular", "faq", "sla_rule"]
KnowledgeAccessClass = Literal["public_policy", "department_private", "restricted_internal"]
KnowledgeIngestionStatus = Literal[
    "pending",
    "indexed",
    "stale",
    "failed_provider",
    "revoked",
    "deleted",
]
IncidentLinkStatus = Literal["PROPOSED", "LINKED", "REJECTED", "UNLINKED"]


class DepartmentKnowledgeCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    department_id: UUID
    jurisdiction_id: UUID | None = None
    source_key: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9][a-z0-9_-]{1,79}$")
    title: str = Field(min_length=2, max_length=240)
    source_type: KnowledgeSourceType = "procedure"
    content_body: str = Field(min_length=10, max_length=40000)
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    retention_until: datetime | None = None
    access_classification: KnowledgeAccessClass = "department_private"
    cross_department_readable: bool = False


class DepartmentKnowledgeUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=2, max_length=240)
    source_type: KnowledgeSourceType | None = None
    jurisdiction_id: UUID | None = None
    clear_jurisdiction: bool = False
    content_body: str | None = Field(default=None, min_length=10, max_length=40000)
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    retention_until: datetime | None = None
    access_classification: KnowledgeAccessClass | None = None
    cross_department_readable: bool | None = None


class DepartmentKnowledgeSourceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    department_id: UUID
    department_code: str | None = None
    department_name: str | None = None
    jurisdiction_id: UUID | None = None
    jurisdiction_name: str | None = None
    source_key: str
    title: str
    source_type: KnowledgeSourceType
    content_body: str
    content_sha256: str
    version: int
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    retention_until: datetime | None = None
    access_classification: KnowledgeAccessClass
    cross_department_readable: bool = False
    ingestion_status: KnowledgeIngestionStatus
    embedding_model: str | None = None
    embedding_version: str | None = None
    embedding_dimensions: int | None = None
    chunk_count: int = 0
    is_active: bool = True
    revoked_at: datetime | None = None
    deleted_at: datetime | None = None
    last_indexed_at: datetime | None = None
    last_error_code: str | None = None
    last_error_detail: str | None = None
    created_at: datetime
    updated_at: datetime


class KnowledgeChunkRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    source_id: UUID
    department_id: UUID
    jurisdiction_id: UUID | None = None
    chunk_index: int
    chunk_text: str
    content_sha256: str
    embedding_model: str | None = None
    embedding_version: str | None = None
    embedding_dimensions: int | None = None
    embedding_values: list[float] | None = None


class KnowledgeCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: UUID
    chunk_id: UUID
    department_id: UUID
    department_code: str | None = None
    source_key: str
    title: str
    source_type: KnowledgeSourceType
    version: int
    access_classification: KnowledgeAccessClass
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    similarity_score: float
    excerpt: str


class DepartmentKnowledgeSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    department_id: UUID | None = None
    query: str = Field(min_length=2, max_length=1000)
    top_k: int = Field(default=4, ge=1, le=10)


class DepartmentKnowledgeSearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    department_id: UUID
    query: str
    retrieval_mode: Literal["vector_rag", "unavailable", "no_indexed_sources"]
    reliable: bool
    notice: str
    embedding_model: str | None = None
    embedding_version: str | None = None
    degraded_reason: str | None = None
    cache_hit: bool = False
    citations: list[KnowledgeCitation] = Field(default_factory=list)


class ReindexKnowledgeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    processed_sources: int
    indexed_sources: int
    failed_sources: int
    embedding_model: str | None = None
    embedding_version: str | None = None
    sources: list[DepartmentKnowledgeSourceRecord] = Field(default_factory=list)


# -----------------------------------------------------------------------------
# Related-Incident Server-Side Detection & Human Review Contracts
# -----------------------------------------------------------------------------


class ServerIncidentCandidate(BaseModel):
    """Server-loaded authorized candidate grievance record (never caller-supplied in live path)."""

    model_config = ConfigDict(extra="forbid")

    grievance_id: UUID
    tracking_ref: str
    citizen_user_id: UUID
    department_id: UUID
    jurisdiction_id: UUID | None = None
    jurisdiction_name: str | None = None
    category_id: str | None = None
    status: str
    priority: str
    title: str
    description: str
    broad_locality: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    postgis_distance_meters: float | None = None
    is_sensitive: bool = False
    sla_due_at: datetime | None = None
    created_at: datetime
    existing_text_embedding: list[float] | None = None
    existing_embedding_model: str | None = None
    existing_embedding_version: str | None = None
    existing_embedding_dimensions: int | None = None
    evidence_image_bytes: list[bytes] = Field(default_factory=list)


class RelatedIncidentSuggestionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_grievance_id: UUID
    target_tracking_ref: str
    target_status: str
    target_sla_due_at: datetime | None = None
    target_category_id: str | None = None
    target_jurisdiction_name: str | None = None
    target_title: str
    match_type: RelatedIncidentMatchType
    similarity_score: float = Field(ge=0.0, le=0.99)
    semantic_similarity: float | None = None
    lexical_similarity: float = 0.0
    image_similarity: float | None = None
    distance_meters: float | None = None
    hours_apart: float | None = None
    matched_signals: list[str] = Field(default_factory=list)
    explanation: str
    is_ai_suggestion: Literal[True] = True
    caution_notice: str = (
        "AI-generated candidate suggestion—verify before linking. "
        "Individual citizen grievances, references, and SLA deadlines remain separate."
    )


class ServerRelatedIncidentSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    grievance_ref_or_id: str = Field(min_length=2, max_length=128)
    limit: int = Field(default=6, ge=1, le=20)


class ServerRelatedIncidentSearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_grievance_id: UUID
    source_tracking_ref: str
    source_status: str
    source_sla_due_at: datetime | None = None
    candidate_pool_size: int
    semantic_mode: Literal["embedding_vector", "provider_unavailable"]
    embedding_model: str | None = None
    embedding_version: str | None = None
    image_similarity_enabled: bool = False
    image_similarity_reason: str
    degraded_reason: str | None = None
    preserve_individual_references: Literal[True] = True
    suggestions: list[RelatedIncidentSuggestionView] = Field(default_factory=list)


class IncidentLinkProposalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_grievance_id: UUID
    target_grievance_id: UUID
    incident_id: UUID | None = None
    incident_title: str | None = Field(default=None, min_length=3, max_length=200)
    match_type: str = Field(default="multi_citizen_same_incident", max_length=64)
    similarity_score: float | None = Field(default=None, ge=0.0, le=1.0)
    signal_summary: dict[str, Any] = Field(default_factory=dict)
    explanation: str = Field(default="", max_length=500)


class IncidentLinkDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject", "unlink"]
    note: str = Field(default="", max_length=500)


class IncidentLinkRecordView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    incident_id: UUID
    incident_ref: str
    incident_title: str
    incident_status: str
    department_id: UUID
    grievance_id: UUID
    tracking_ref: str
    grievance_status: str
    grievance_sla_due_at: datetime | None = None
    source_grievance_id: UUID | None = None
    link_status: IncidentLinkStatus
    similarity_score: float | None = None
    match_type: str | None = None
    explanation: str | None = None
    signal_summary: dict[str, Any] = Field(default_factory=dict)
    reviewed_by_user_id: UUID | None = None
    reviewed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class StaffIncidentsOverviewResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    links: list[IncidentLinkRecordView] = Field(default_factory=list)
    cnn_evaluation: CnnEvaluationReport
