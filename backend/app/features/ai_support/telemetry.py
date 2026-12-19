"""PII-safe telemetry emitter for Citizen Support AI (A00/A09)."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any, Literal, Protocol

from app.features.ai_support.schemas import TelemetryEvent

logger = logging.getLogger("loksuno.ai_support.telemetry")

_FORBIDDEN_TELEMETRY_KEYS = frozenset(
    {
        "raw_message",
        "content",
        "message",
        "description",
        "grievance_description",
        "email",
        "phone",
        "phone_number",
        "tracking_ref",
        "gps",
        "latitude",
        "longitude",
        "exact_point",
        "access_token",
        "token",
        "password",
        "api_key",
        "secret",
    }
)


def scrub_safe_dimensions(dimensions: dict[str, Any]) -> dict[str, Any]:
    """Drop any forbidden PII or secret keys before telemetry emission."""
    cleaned: dict[str, Any] = {}
    for key, val in dimensions.items():
        if key.lower() in _FORBIDDEN_TELEMETRY_KEYS:
            continue
        if isinstance(val, (str, int, float, bool)) or val is None:
            cleaned[key] = val
    return cleaned


class SupportTelemetryEmitter(Protocol):
    """Protocol for emitting non-PII citizen_support telemetry events."""

    def emit(
        self,
        event_type: str,
        *,
        outcome: Literal["success", "unresolved", "failed", "cancelled", "blocked"],
        trace_id: str,
        safe_dimensions: dict[str, Any] | None = None,
    ) -> TelemetryEvent: ...


class InMemoryTelemetryEmitter:
    """Reusable telemetry collector for tests, evaluation, and structured logging."""

    def __init__(self) -> None:
        self.events: list[TelemetryEvent] = []

    def emit(
        self,
        event_type: str,
        *,
        outcome: Literal["success", "unresolved", "failed", "cancelled", "blocked"],
        trace_id: str,
        safe_dimensions: dict[str, Any] | None = None,
    ) -> TelemetryEvent:
        event = TelemetryEvent(
            event_id=uuid.uuid4(),
            domain="citizen_support",
            event_type=event_type,
            timestamp=datetime.now(UTC),
            outcome=outcome,
            trace_id=trace_id,
            safe_dimensions=scrub_safe_dimensions(safe_dimensions or {}),
        )
        self.events.append(event)
        logger.info(
            "telemetry domain=%s event_type=%s outcome=%s trace_id=%s",
            event.domain,
            event.event_type,
            event.outcome,
            event.trace_id,
        )
        return event
