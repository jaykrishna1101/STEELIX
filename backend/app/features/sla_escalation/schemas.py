"""Pydantic schemas for O10 Automatic SLA Escalation Rules."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

EscalationTier = Literal["L1_WARNING", "L2_OVERDUE", "L2_CRITICAL_ACK"]


class EscalationCandidateItem(BaseModel):
    """Open grievance meeting SLA warning or breach escalation criteria."""

    grievance_id: uuid.UUID
    tracking_ref: str
    title: str
    canonical_status: str
    priority: str
    department_id: uuid.UUID | None
    department_name: str | None
    assigned_officer_id: uuid.UUID | None
    sla_due_at: datetime | None
    critical_ack_due_at: datetime | None
    escalation_tier: EscalationTier
    trigger_kind: str
    hours_remaining: float
    already_notified: bool = False


class EscalationListResponse(BaseModel):
    """List of active escalation candidates within staff scope."""

    evaluation_mode: Literal["persisted", "computed_migration_pending"]
    total: int
    items: list[EscalationCandidateItem]


class EscalationEvaluateResponse(BaseModel):
    """Summary returned after evaluating and emitting SLA escalations."""

    evaluation_mode: Literal["persisted", "dry_run_migration_pending"]
    evaluated_count: int
    newly_escalated_count: int
    duplicate_skipped_count: int
    items: list[EscalationCandidateItem]
