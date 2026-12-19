"""Tests for A09 citizen_support metrics aggregation, authorisation, and PII safety."""

from __future__ import annotations

import uuid

from fastapi import FastAPI, HTTPException, status
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen
from app.features.ai_support.dependencies import (
    get_support_telemetry,
    require_support_representative,
)
from app.features.ai_support.metrics import compute_support_metrics
from app.features.ai_support.router import router as ai_support_router
from app.features.ai_support.telemetry import InMemoryTelemetryEmitter


def test_a09_metrics_aggregation_distinguishes_requests_from_completed_handoffs() -> None:
    telemetry = InMemoryTelemetryEmitter()
    telemetry.emit("support.session.started", outcome="success", trace_id="t1")
    telemetry.emit(
        "support.response.generated",
        outcome="success",
        trace_id="t1",
        safe_dimensions={
            "locale": "mr",
            "citations_count": 2,
            "provider_used": "gemini",
            "fallback_used": False,
        },
    )
    telemetry.emit(
        "support.response.generated",
        outcome="success",
        trace_id="t2",
        safe_dimensions={
            "locale": "en",
            "citations_count": 0,
            "provider_used": "ollama",
            "fallback_used": True,
        },
    )
    telemetry.emit(
        "support.provider.latency",
        outcome="success",
        trace_id="t1",
        safe_dimensions={"latency_ms": 120},
    )
    telemetry.emit(
        "support.tool.succeeded",
        outcome="success",
        trace_id="t1",
        safe_dimensions={"tool_name": "knowledge_search"},
    )
    telemetry.emit(
        "support.tool.failed",
        outcome="failed",
        trace_id="t2",
        safe_dimensions={"tool_name": "personal_grievance_lookup"},
    )
    telemetry.emit("support.handoff.requested", outcome="success", trace_id="t1")
    telemetry.emit("support.callback.requested", outcome="success", trace_id="t1")
    telemetry.emit(
        "support.feedback.submitted",
        outcome="success",
        trace_id="t1",
        safe_dimensions={"helpful": True},
    )

    summary = compute_support_metrics(telemetry.events)
    assert summary.domain == "citizen_support"
    assert summary.sessions_started == 1
    assert summary.questions_answered == 2
    assert summary.gemini_usage == 1
    assert summary.ollama_fallback_usage == 1
    assert summary.rag_retrieval_success == 1
    assert summary.personal_tool_failure == 1
    assert summary.human_support_requests == 1
    # Created ticket MUST NOT count as completed handoff
    assert summary.completed_handoffs == 0
    assert summary.callback_requests == 1
    assert summary.citation_coverage_ratio == 0.5
    assert summary.language_usage == {"mr": 1, "en": 1}
    assert summary.feedback_helpful == 1


def test_a09_metrics_endpoint_requires_rep_and_records_tour_events() -> None:
    app = FastAPI()
    app.include_router(ai_support_router, prefix="/api/v1")
    telemetry = InMemoryTelemetryEmitter()
    app.dependency_overrides[get_support_telemetry] = lambda: telemetry

    # 1. Unauthorized caller receives 403
    def _deny():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    app.dependency_overrides[require_support_representative] = _deny
    client = TestClient(app)
    assert client.get("/api/v1/ai/support/metrics").status_code == 403

    # 2. Tour events accepted and aggregated when rep is authorized
    t_res = client.post(
        "/api/v1/ai/support/tours/events",
        json={"event": "started", "tour_id": "track_grievance"},
    )
    assert t_res.status_code == 202

    rep = AuthenticatedCitizen(user_id=uuid.uuid4(), email="rep@example.com")
    app.dependency_overrides[require_support_representative] = lambda: rep
    m_res = client.get("/api/v1/ai/support/metrics")
    assert m_res.status_code == 200
    assert m_res.json()["guided_tour_starts"] == 1
