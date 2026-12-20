"""Privacy-safe LangSmith tracing helpers for LokSuno / CivicResolve agents."""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from app.core.config import Settings, get_settings
from app.features.ai_case.guardrails import redact_secrets

logger = logging.getLogger("loksuno.observability.langsmith")

_SENSITIVE_TRACE_KEYS = frozenset(
    {
        "api_key",
        "authorization",
        "password",
        "secret",
        "token",
        "email",
        "phone",
        "mobile",
        "reporter_display_name",
        "reporter_contact_hint",
        "raw_complaint_text",
        "description",
        "latitude",
        "longitude",
        "exact_point",
        "coordinates",
        "address_text",
    }
)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?91[-\s]?)?[6-9]\d{9}(?!\d)")


def is_langsmith_enabled(settings: Settings | None = None) -> bool:
    """Return True only when LangSmith tracing is explicitly enabled and an API key exists."""
    cfg = settings or get_settings()
    if cfg.langsmith_tracing and bool((cfg.langsmith_api_key or "").strip()):
        return True
    env_flag = os.environ.get("LANGSMITH_TRACING", "").strip().lower() in {"1", "true", "yes"}
    env_key = bool(os.environ.get("LANGSMITH_API_KEY", "").strip())
    return env_flag and env_key


def redact_trace_payload(payload: Any) -> Any:
    """Recursively redact PII, confidential complaint text, coordinates, and secrets."""
    if payload is None or isinstance(payload, bool | int | float):
        return payload
    if isinstance(payload, str):
        cleaned = redact_secrets(payload)
        cleaned = _EMAIL_RE.sub("[REDACTED_EMAIL]", cleaned)
        cleaned = _PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
        return cleaned[:500]
    if isinstance(payload, dict):
        sanitized: dict[str, Any] = {}
        for k, v in payload.items():
            key_str = str(k)
            if key_str.lower() in _SENSITIVE_TRACE_KEYS:
                sanitized[key_str] = "[REDACTED]"
            else:
                sanitized[key_str] = redact_trace_payload(v)
        return sanitized
    if isinstance(payload, list | tuple | set):
        return [redact_trace_payload(item) for item in payload]
    return redact_trace_payload(str(payload))


def _resolve_langsmith_config(settings: Settings | None) -> tuple[str, str, str]:
    cfg = settings or get_settings()
    api_key = (cfg.langsmith_api_key or os.environ.get("LANGSMITH_API_KEY") or "").strip()
    project = (
        cfg.langsmith_project or os.environ.get("LANGSMITH_PROJECT") or "civicresolve-nagpur"
    ).strip()
    endpoint = (
        cfg.langsmith_endpoint
        or os.environ.get("LANGSMITH_ENDPOINT")
        or "https://api.smith.langchain.com"
    ).strip()
    return api_key, project, endpoint


@contextmanager
def langsmith_trace_context(
    *,
    settings: Settings | None = None,
    tags: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
) -> Iterator[bool]:
    """Activate LangSmith tracing_context for LangGraph and nested agent spans."""
    if not is_langsmith_enabled(settings):
        yield False
        return

    try:
        from langsmith import Client, tracing_context

        api_key, project, endpoint = _resolve_langsmith_config(settings)
        client = Client(api_key=api_key, api_url=endpoint)
        safe_meta = redact_trace_payload(metadata or {})
        with tracing_context(
            enabled=True,
            project_name=project,
            tags=list(tags or ()),
            metadata=safe_meta if isinstance(safe_meta, dict) else {},
            client=client,
        ):
            yield True
    except Exception:
        logger.debug(
            "LangSmith tracing_context unavailable; continuing without tracing", exc_info=True
        )
        yield False


@contextmanager
def trace_agent_span(
    name: str,
    *,
    run_type: str = "chain",
    settings: Settings | None = None,
    metadata: dict[str, Any] | None = None,
    tags: list[str] | None = None,
    inputs: dict[str, Any] | None = None,
) -> Iterator[None]:
    """Record a single privacy-redacted LangSmith RunTree span if tracing is enabled."""
    if not is_langsmith_enabled(settings):
        yield
        return

    run_tree = None
    ctx = None
    try:
        from langsmith import Client, tracing_context
        from langsmith.run_trees import RunTree

        api_key, project, endpoint = _resolve_langsmith_config(settings)
        client = Client(api_key=api_key, api_url=endpoint)
        safe_inputs = redact_trace_payload(inputs or {})
        safe_meta = redact_trace_payload(metadata or {})
        run_tree = RunTree(
            name=name,
            run_type=run_type,
            inputs=safe_inputs if isinstance(safe_inputs, dict) else {},
            extra={"metadata": safe_meta if isinstance(safe_meta, dict) else {}},
            tags=list(tags or ()),
            project_name=project,
            client=client,
        )
        run_tree.post()
        ctx = tracing_context(
            enabled=True,
            project_name=project,
            parent=run_tree,
            tags=list(tags or ()),
            metadata=safe_meta if isinstance(safe_meta, dict) else {},
            client=client,
        )
        ctx.__enter__()
    except Exception:
        logger.debug("LangSmith span setup skipped for %s", name, exc_info=True)
        run_tree = None
        ctx = None

    try:
        yield
    except Exception as exc:
        if run_tree is not None:
            try:
                run_tree.end(error=redact_secrets(str(exc))[:300])
                run_tree.patch()
            except Exception:
                pass
        raise
    else:
        if run_tree is not None:
            try:
                run_tree.end(outputs={"status": "ok"})
                run_tree.patch()
            except Exception:
                pass
    finally:
        if ctx is not None:
            try:
                ctx.__exit__(None, None, None)
            except Exception:
                pass
