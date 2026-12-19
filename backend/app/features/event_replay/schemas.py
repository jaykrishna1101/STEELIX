"""Pydantic schemas for V10 Operational Event Replay."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

EventType = Literal["STATUS_TRANSITION", "ASSIGNMENT", "ESCALATION", "AUDIT_ACTION", "NOTE_LOGGED"]


class OperationalEventItem(BaseModel):
    """Deterministic timeline event item."""

    event_id: str
    event_type: EventType
    timestamp: datetime
    actor_kind: str
    summary: str
    payload: dict[str, Any] = Field(default_factory=dict)
    sequence_index: int


class OperationalReplayResponse(BaseModel):
    """Chronologically sorted events for a grievance."""

    grievance_id: uuid.UUID
    tracking_ref: str
    events: list[OperationalEventItem]
    total_events: int
    storage_mode: Literal["persisted", "degraded", "in_memory", "migration_pending"] = "in_memory"


class HistoricalStateReconstruction(BaseModel):
    """Point-in-time reconstructed grievance status and operational scope."""

    grievance_id: uuid.UUID
    as_of_timestamp: datetime
    status_at_time: str
    assigned_officer_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    events_replayed: int
    last_event_applied: str | None = None
    storage_mode: Literal["persisted", "degraded", "in_memory", "migration_pending"] = "persisted"
