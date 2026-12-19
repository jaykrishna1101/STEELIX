"""Privacy-safe A09 support-domain metrics aggregation (domain='citizen_support')."""

from __future__ import annotations

from collections import Counter
from typing import Literal

from app.features.ai_support.schemas import StrictSupportModel, TelemetryEvent


class TourTelemetryRequest(StrictSupportModel):
    """Privacy-safe A08 tour event posted by the frontend."""

    event: Literal["started", "completed", "failed"]
    tour_id: str


class SupportMetricsSummary(StrictSupportModel):
    """Aggregate citizen_support metrics derived strictly from observed events."""

    domain: Literal["citizen_support"] = "citizen_support"
    sessions_started: int = 0
    questions_answered: int = 0
    unanswered_questions: int = 0
    clarification_requests: int = 0
    rag_retrieval_success: int = 0
    rag_retrieval_failure: int = 0
    citation_coverage_ratio: float = 0.0
    personal_tool_success: int = 0
    personal_tool_failure: int = 0
    human_support_requests: int = 0
    completed_handoffs: int = 0
    callback_requests: int = 0
    provider_failures: int = 0
    gemini_usage: int = 0
    ollama_fallback_usage: int = 0
    average_response_latency_ms: float = 0.0
    language_usage: dict[str, int] = {}
    voice_usage: int = 0
    guided_tour_starts: int = 0
    guided_tour_completions: int = 0
    guided_tour_failures: int = 0
    feedback_helpful: int = 0
    feedback_not_helpful: int = 0
    disclaimer: str = (
        "Citizen support metrics only; never counts AI answers as resolved government "
        "grievances or queued tickets as completed human handoffs."
    )


def compute_support_metrics(events: list[TelemetryEvent]) -> SupportMetricsSummary:
    """Compute real observed metrics from telemetry events without fabrication."""
    support_events = [e for e in events if e.domain == "citizen_support"]

    sessions_started = 0
    questions_answered = 0
    unanswered_questions = 0
    clarification_requests = 0
    rag_ok = 0
    rag_fail = 0
    cited_responses = 0
    personal_ok = 0
    personal_fail = 0
    handoff_requests = 0
    completed_handoffs = 0
    callback_requests = 0
    provider_failures = 0
    gemini_usage = 0
    ollama_fallback_usage = 0
    latencies: list[int] = []
    lang_counts: Counter[str] = Counter()
    voice_usage = 0
    tour_starts = 0
    tour_completions = 0
    tour_failures = 0
    fb_helpful = 0
    fb_not_helpful = 0

    for ev in support_events:
        dims = ev.safe_dimensions
        et = ev.event_type

        if et == "support.session.started":
            sessions_started += 1
        elif et == "support.response.generated":
            if ev.outcome == "success":
                questions_answered += 1
            else:
                unanswered_questions += 1
            if int(dims.get("citations_count") or 0) > 0:
                cited_responses += 1
            loc = dims.get("locale")
            if isinstance(loc, str) and loc:
                lang_counts[loc] += 1
            prov = dims.get("provider_used")
            if prov == "gemini":
                gemini_usage += 1
            if dims.get("fallback_used") is True or prov == "ollama":
                ollama_fallback_usage += 1
        elif et == "support.provider.unavailable":
            provider_failures += 1
            unanswered_questions += 1
        elif et == "support.provider.latency":
            lat = dims.get("latency_ms")
            if isinstance(lat, (int, float)):
                latencies.append(int(lat))
        elif et == "support.clarification.requested":
            clarification_requests += 1
        elif et == "support.tool.succeeded":
            if dims.get("tool_name") == "knowledge_search":
                rag_ok += 1
            elif dims.get("tool_name") == "personal_grievance_lookup":
                personal_ok += 1
        elif et == "support.tool.failed":
            if dims.get("tool_name") == "knowledge_search":
                rag_fail += 1
            elif dims.get("tool_name") == "personal_grievance_lookup":
                personal_fail += 1
        elif et == "support.handoff.requested":
            handoff_requests += 1
        elif et == "support.handoff.completed":
            completed_handoffs += 1
        elif et == "support.callback.requested":
            callback_requests += 1
        elif et == "support.voice.turn":
            voice_usage += 1
        elif et == "support.tour.event":
            action = dims.get("event")
            if action == "started":
                tour_starts += 1
            elif action == "completed":
                tour_completions += 1
            elif action == "failed":
                tour_failures += 1
        elif et == "support.feedback.submitted":
            if dims.get("helpful") is True:
                fb_helpful += 1
            elif dims.get("helpful") is False:
                fb_not_helpful += 1

    total_answers = questions_answered + unanswered_questions
    cit_ratio = round(cited_responses / total_answers, 3) if total_answers > 0 else 0.0
    avg_lat = round(sum(latencies) / len(latencies), 2) if latencies else 0.0

    return SupportMetricsSummary(
        sessions_started=sessions_started,
        questions_answered=questions_answered,
        unanswered_questions=unanswered_questions,
        clarification_requests=clarification_requests,
        rag_retrieval_success=rag_ok,
        rag_retrieval_failure=rag_fail,
        citation_coverage_ratio=cit_ratio,
        personal_tool_success=personal_ok,
        personal_tool_failure=personal_fail,
        human_support_requests=handoff_requests,
        completed_handoffs=completed_handoffs,
        callback_requests=callback_requests,
        provider_failures=provider_failures,
        gemini_usage=gemini_usage,
        ollama_fallback_usage=ollama_fallback_usage,
        average_response_latency_ms=avg_lat,
        language_usage=dict(lang_counts),
        voice_usage=voice_usage,
        guided_tour_starts=tour_starts,
        guided_tour_completions=tour_completions,
        guided_tour_failures=tour_failures,
        feedback_helpful=fb_helpful,
        feedback_not_helpful=fb_not_helpful,
    )
