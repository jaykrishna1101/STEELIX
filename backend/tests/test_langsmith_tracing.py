"""Tests for privacy-safe LangSmith tracing integration."""

from __future__ import annotations

from app.core.config import Settings
from app.integrations.observability.langsmith_tracing import (
    is_langsmith_enabled,
    langsmith_trace_context,
    redact_trace_payload,
    trace_agent_span,
)


def test_langsmith_disabled_by_default() -> None:
    cfg = Settings(langsmith_tracing=False, langsmith_api_key=None)
    assert is_langsmith_enabled(cfg) is False

    cfg_no_key = Settings(langsmith_tracing=True, langsmith_api_key="")
    assert is_langsmith_enabled(cfg_no_key) is False

    cfg_ready = Settings(langsmith_tracing=True, langsmith_api_key="ls__test_dummy")
    assert is_langsmith_enabled(cfg_ready) is True


def test_redact_trace_payload_strips_pii_and_secrets() -> None:
    raw = {
        "tracking_ref": "LS-2026-0001",
        "email": "citizen@example.com",
        "phone": "9876543210",
        "raw_complaint_text": "Confidential complaint text",
        "latitude": 21.1458,
        "longitude": 79.0882,
        "note": "Reach me at citizen@example.com or 9876543210",
    }
    redacted = redact_trace_payload(raw)
    assert redacted["tracking_ref"] == "LS-2026-0001"
    assert redacted["email"] == "[REDACTED]"
    assert redacted["phone"] == "[REDACTED]"
    assert redacted["raw_complaint_text"] == "[REDACTED]"
    assert redacted["latitude"] == "[REDACTED]"
    assert redacted["longitude"] == "[REDACTED]"
    assert "citizen@example.com" not in redacted["note"]
    assert "9876543210" not in redacted["note"]


def test_trace_helpers_are_fail_safe_when_disabled_or_unreachable() -> None:
    disabled_cfg = Settings(langsmith_tracing=False)
    with langsmith_trace_context(settings=disabled_cfg) as active:
        assert active is False
    with trace_agent_span("test_span", settings=disabled_cfg):
        pass

    # Even with tracing enabled and an unreachable endpoint, business logic must not fail
    bad_cfg = Settings(
        langsmith_tracing=True,
        langsmith_api_key="ls__test_dummy",
        langsmith_endpoint="http://127.0.0.1:1",
    )
    executed = False
    with trace_agent_span("test_unreachable", settings=bad_cfg, inputs={"tracking_ref": "LS-1"}):
        executed = True
    assert executed is True
