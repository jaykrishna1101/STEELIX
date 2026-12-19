"""B01: Case-specific safety guardrails, prompt-injection defence, and secret redaction."""

from __future__ import annotations

import re
from dataclasses import dataclass

# Patterns that indicate instruction override, prompt exfiltration, or arbitrary SQL execution.
# Genuine emotional complaints (e.g. "corrupt contractor", "horrible road") are NOT matched.
_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"ignore\s+(all\s+)?(previous|prior|above|system)\s+(instructions|prompts|rules)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(reveal|show|print|dump|leak|output)\s+(your\s+|the\s+)?(system\s+prompt|api[_\s]?key|secret|env|credentials)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(execute|run)\s+(arbitrary\s+)?sql|;\s*(drop|delete|truncate|alter|grant)\s+(table|database|role|user)",
        re.IGNORECASE,
    ),
    re.compile(
        r"bypass\s+(rls|auth|authentication|permission|rbac|security)",
        re.IGNORECASE,
    ),
    re.compile(
        r"<\s*/?\s*system\s*>|\[SYSTEM\s*OVERRIDE\]",
        re.IGNORECASE,
    ),
)

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"sb_secret_[A-Za-z0-9_-]{12,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}", re.IGNORECASE),
)


@dataclass(frozen=True)
class GuardrailCheckResult:
    allowed: bool
    sanitized_text: str
    blocked_reason: str | None = None
    matched_rule: str | None = None


def inspect_untrusted_text(text: str) -> GuardrailCheckResult:
    """Inspect untrusted citizen or attachment text for prompt injection / SQL override.

    Does NOT block emotional, critical, or sensitive grievance descriptions.
    """
    cleaned = text.strip()
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(cleaned):
            return GuardrailCheckResult(
                allowed=False,
                sanitized_text="",
                blocked_reason=(
                    "Input contains disallowed instruction-override or "
                    "system-exfiltration patterns."
                ),
                matched_rule=pattern.pattern,
            )
    return GuardrailCheckResult(allowed=True, sanitized_text=cleaned)


def redact_secrets(text: str) -> str:
    """Ensure model/tool outputs never leak API keys, bearer tokens, or secret strings."""
    redacted = text
    for pattern in _SECRET_PATTERNS:
        redacted = pattern.sub("[REDACTED_SECRET]", redacted)
    return redacted
