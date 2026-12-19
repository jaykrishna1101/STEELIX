"""Tests for B00 Case Intelligence Domain Contract invariants."""

from __future__ import annotations

import inspect

import pytest
from pydantic import ValidationError

from app.features.ai_case import contracts


def test_b00_explicit_submission_requires_true_confirmation() -> None:
    with pytest.raises(ValidationError):
        contracts.ExplicitSubmissionConfirmation(
            draft_id="draft-123",
            explicit_user_confirmed=False,
        )

    confirmed = contracts.ExplicitSubmissionConfirmation(
        draft_id="draft-123",
        explicit_user_confirmed=True,
    )
    assert confirmed.explicit_user_confirmed is True


def test_b00_human_review_threshold_and_sensitivity_rules() -> None:
    assert contracts.requires_human_review(0.69) is True
    assert contracts.requires_human_review(0.70) is False
    assert contracts.requires_human_review(0.95, is_sensitive=True) is True
    assert contracts.classify_confidence_band(0.90) == contracts.ConfidenceBand.HIGH
    assert contracts.classify_confidence_band(0.75) == contracts.ConfidenceBand.MEDIUM
    assert contracts.classify_confidence_band(0.50) == contracts.ConfidenceBand.LOW


def test_b00_shared_metrics_event_uses_case_operations_domain() -> None:
    event = contracts.CaseMetricsEvent(
        event_type="draft_created",
        outcome=contracts.CaseEventOutcome.SUCCESS,
        trace_id="trace-001",
        latency_ms=42,
        safe_dimensions={"language": "mr", "has_evidence": True},
    )
    assert event.domain == "case_operations"
    assert event.latency_ms == 42


def test_b00_no_dependency_on_developer_a_support_domain() -> None:
    source = inspect.getsource(contracts)
    assert "ai_support" not in source
    assert "ai-support" not in source
