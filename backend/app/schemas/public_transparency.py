"""Pydantic v2 schemas for P7 Public Transparency Aggregate Data API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.officer_performance import MetricDefinitionInfo, SlaMetricSlot
from app.schemas.officer_pivot import PivotDataSource

PublicTrendGrain = Literal["week", "month"]


class PublicSuppressedValue(BaseModel):
    """Public aggregate count obeying k=5 primary + secondary suppression."""

    value: int | None
    suppressed: bool
    suppression_reason: str | None = None
    threshold: int = 5


class PublicDistributionItem(BaseModel):
    """Public distribution bucket (status or priority) with suppression metadata."""

    key: str
    label: str
    count: PublicSuppressedValue


class PublicTransparencyProvenance(BaseModel):
    """Explicit disclosure, privacy, and source-separation metadata."""

    data_source: PivotDataSource
    p4_provider_id: str
    k_threshold: int
    secondary_suppression_applied: bool = True
    sensitive_excluded: bool = True
    identity_hiding_excluded: bool = True
    drafts_excluded: bool = True
    synthetic_blended: bool = False
    generated_at: datetime


class PublicTransparencySummaryResponse(BaseModel):
    """Top-level public transparency summary using O15 metric definitions."""

    provenance: PublicTransparencyProvenance
    total_eligible: PublicSuppressedValue
    active_backlog: PublicSuppressedValue
    resolved_or_closed_count: PublicSuppressedValue
    resolution_rate_pct: float | None = None
    median_resolution_hours: float | None = None
    sla_compliance: SlaMetricSlot
    status_distribution: list[PublicDistributionItem] = Field(default_factory=list)
    priority_distribution: list[PublicDistributionItem] = Field(default_factory=list)
    metric_definitions: list[MetricDefinitionInfo] = Field(default_factory=list)


class PublicDepartmentAggregateItem(BaseModel):
    """Department-level public aggregate row (no staff PII)."""

    department_id: uuid.UUID
    department_code: str
    department_name: str
    total_eligible: PublicSuppressedValue
    active_backlog: PublicSuppressedValue
    resolved_or_closed_count: PublicSuppressedValue
    resolution_rate_pct: float | None = None
    median_resolution_hours: float | None = None
    sla_compliance: SlaMetricSlot


class PublicDepartmentsResponse(BaseModel):
    """Paginated department-wise public transparency response."""

    provenance: PublicTransparencyProvenance
    items: list[PublicDepartmentAggregateItem] = Field(default_factory=list)
    metric_definitions: list[MetricDefinitionInfo] = Field(default_factory=list)


class PublicCategoryAggregateItem(BaseModel):
    """Category-wise public aggregate row."""

    category_id: str
    category_name: str
    total_eligible: PublicSuppressedValue
    resolved_or_closed_count: PublicSuppressedValue
    resolution_rate_pct: float | None = None


class PublicCategoriesResponse(BaseModel):
    """Category-wise public transparency response."""

    provenance: PublicTransparencyProvenance
    items: list[PublicCategoryAggregateItem] = Field(default_factory=list)
    metric_definitions: list[MetricDefinitionInfo] = Field(default_factory=list)


class PublicTrendBucketItem(BaseModel):
    """Coarse weekly/monthly public trend bucket."""

    period_key: str
    period_label: str
    total_eligible: PublicSuppressedValue
    resolved_or_closed_count: PublicSuppressedValue
    resolution_rate_pct: float | None = None


class PublicTrendsResponse(BaseModel):
    """Coarse time-based public trend response (week/month only)."""

    provenance: PublicTransparencyProvenance
    grain: PublicTrendGrain
    items: list[PublicTrendBucketItem] = Field(default_factory=list)
    metric_definitions: list[MetricDefinitionInfo] = Field(default_factory=list)
