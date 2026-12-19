"""Bounded conversation memory management (A00/A01)."""

from __future__ import annotations

import re
from typing import Literal

from app.features.ai_support.schemas import (
    ConversationContextWindow,
    ConversationState,
    GrievanceDraftProgressState,
    GuidanceSessionState,
    SessionAttachmentSummary,
    SupportedLocale,
    SupportMessageRecord,
)

_TRACKING_REF_RE = re.compile(r"^[A-Z0-9-]{4,32}$")


def estimate_tokens(text: str) -> int:
    """Conservative token estimate (~4 chars per token, minimum 1)."""
    return max(1, (len(text) + 3) // 4)


class BoundedMemoryManager:
    """Enforces 20-turn and ~8,000-token context caps and prevents PII leakage in state."""

    def __init__(self, *, max_turns: int = 20, max_tokens: int = 8000) -> None:
        self.max_turns = max_turns
        self.max_tokens = max_tokens

    def build_context_window(
        self,
        messages: list[SupportMessageRecord],
        state: ConversationState,
        *,
        redact_personal_turns: bool = False,
    ) -> ConversationContextWindow:
        """Select the most recent turns fitting within both turn and token bounds."""
        recent_slice = messages[-self.max_turns :]
        selected: list[dict[str, str]] = []
        total_tokens = 0

        for msg in reversed(recent_slice):
            role = "user" if msg.role == "citizen" else "assistant"
            content = msg.content
            if redact_personal_turns and role == "assistant":
                used_personal = any(
                    t.tool_name == "personal_grievance_lookup" for t in msg.tool_calls_summary
                )
                if used_personal or msg.intent == "support.personal_grievance_status":
                    content = "[PERSONAL_GRIEVANCE_SUMMARY_REDACTED]"
            msg_tokens = estimate_tokens(content) + 4
            if selected and (total_tokens + msg_tokens > self.max_tokens):
                break
            if not selected and msg_tokens > self.max_tokens:
                # Truncate oversized single message safely to fit budget
                char_budget = max(100, (self.max_tokens - 4) * 4)
                selected.append({"role": role, "content": content[:char_budget]})
                total_tokens += self.max_tokens
                break
            selected.append({"role": role, "content": content})
            total_tokens += msg_tokens

        selected.reverse()
        truncated_turns = max(0, len(messages) - len(selected))

        return ConversationContextWindow(
            messages=selected,
            estimated_tokens=total_tokens,
            truncated_turns=truncated_turns,
            state=state,
        )

    def update_state(
        self,
        current: ConversationState,
        *,
        intent: str,
        clarification_needed: bool,
        language: SupportedLocale,
        active_grievance_ref: str | None = None,
        guidance_state: GuidanceSessionState | None = None,
        active_task: Literal["none", "grievance_drafting", "ui_guidance"] | None = None,
        draft_state: GrievanceDraftProgressState | None = None,
        session_attachments: list[SessionAttachmentSummary] | None = None,
    ) -> ConversationState:
        """Return updated bounded non-PII ConversationState."""
        safe_ref = current.active_grievance_ref
        if active_grievance_ref and _TRACKING_REF_RE.match(active_grievance_ref):
            safe_ref = active_grievance_ref

        attempts = (current.clarification_attempts + 1) if clarification_needed else 0
        return ConversationState(
            active_intent=intent,
            active_task=active_task if active_task is not None else current.active_task,
            clarification_pending=clarification_needed,
            clarification_attempts=min(attempts, 5),
            preferred_language=language,
            active_grievance_ref=safe_ref,
            guidance_state=guidance_state or current.guidance_state,
            draft_state=draft_state if draft_state is not None else current.draft_state,
            session_attachments=(
                session_attachments[-10:]
                if session_attachments is not None
                else current.session_attachments
            ),
        )
