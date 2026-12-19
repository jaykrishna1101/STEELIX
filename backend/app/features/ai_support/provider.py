"""Server-side LLM provider abstraction, Gemini primary, and Ollama fallback (A01)."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.features.ai_support.config import AiSupportSettings
from app.features.ai_support.errors import SupportErrorCode, SupportRuntimeError
from app.features.ai_support.schemas import (
    ConfidenceBand,
    PageContext,
    PrefilledGrievanceDraft,
    SupportedLocale,
)

logger = logging.getLogger(__name__)

_EMBEDDING_NAME_HINTS = ("embed", "minilm", "bge-", "nomic-embed", "mxbai-embed", "e5-")


class ProposedToolCall(BaseModel):
    """Structured tool-call proposal emitted by the LLM (untrusted until validated)."""

    model_config = ConfigDict(extra="forbid")

    call_id: str = Field(..., min_length=1, max_length=64)
    tool_name: str = Field(..., min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)


class SupportLLMResponse(BaseModel):
    """Structured response parsed from SupportLLMProvider."""

    model_config = ConfigDict(extra="forbid")

    intent: str = Field(..., min_length=1, max_length=64)
    confidence_band: ConfidenceBand = "medium"
    clarification_needed: bool = False
    clarifying_question: str | None = Field(default=None, max_length=600)
    reply: str = Field(..., min_length=1, max_length=4000)
    language: SupportedLocale = "en"
    proposed_tool_calls: list[ProposedToolCall] = Field(default_factory=list)
    suggested_topic_ids: list[str] = Field(default_factory=list)
    handoff_recommended: bool = False
    grievance_draft: PrefilledGrievanceDraft | None = None
    draft_stage: Literal["none", "gathering_info", "ready_to_prefill"] = "none"
    client_action: Literal[
        "none", "request_live_location", "prompt_evidence_upload", "prefill_grievance_form"
    ] = "none"
    missing_fields: list[str] = Field(default_factory=list)
    known_facts: dict[str, str] = Field(default_factory=dict)
    attach_uploaded_files_to_form: bool = False


@dataclass(frozen=True)
class PromptImageInput:
    """Normalized image attachment passed to multimodal LLM providers."""

    filename: str
    mime_type: str
    base64_data: str


@dataclass(frozen=True)
class SupportLLMRequest:
    """Provider-agnostic request assembled by the Citizen Support Orchestrator."""

    system_prompt: str
    user_message: str
    context_messages: list[dict[str, str]]
    preferred_language: SupportedLocale
    page_context: PageContext | None = None
    available_tools: list[dict[str, Any]] = field(default_factory=list)
    trace_id: str = ""
    images: list[PromptImageInput] = field(default_factory=list)


@dataclass(frozen=True)
class ProviderTurnResult:
    """Validated LLM response paired with safe provider diagnostics."""

    response: SupportLLMResponse
    provider_used: str
    model_used: str
    fallback_used: bool = False


class SupportLLMProvider(Protocol):
    """Provider abstraction keeping SDK/HTTP details outside the orchestrator."""

    async def generate_support_turn(self, request: SupportLLMRequest) -> SupportLLMResponse:
        """Generate a structured support turn or raise SupportRuntimeError."""


def _extract_json_object(raw_content: str) -> dict[str, Any]:
    """Parse structured JSON from provider text, stripping optional markdown fences."""
    text = raw_content.strip()
    fence_match = re.match(r"^```(?:json)?\s*\n?(.*?)\n?```$", text, flags=re.DOTALL | re.I)
    if fence_match:
        text = fence_match.group(1).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            raise
        parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, dict):
        raise json.JSONDecodeError("Expected JSON object", text, 0)
    return parsed


def _build_chat_messages(
    request: SupportLLMRequest,
    *,
    ollama_mode: bool = False,
) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = [{"role": "system", "content": request.system_prompt}]
    messages.extend(request.context_messages)
    user_text = f"[UNTRUSTED_CITIZEN_INPUT]\n{request.user_message}\n[/UNTRUSTED_CITIZEN_INPUT]"
    if not request.images:
        messages.append({"role": "user", "content": user_text})
        return messages

    if ollama_mode:
        messages.append(
            {
                "role": "user",
                "content": user_text,
                "images": [img.base64_data for img in request.images],
            }
        )
        return messages

    content_blocks: list[dict[str, Any]] = [{"type": "text", "text": user_text}]
    for img in request.images:
        content_blocks.append(
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:{img.mime_type};base64,{img.base64_data}",
                },
            }
        )
    messages.append({"role": "user", "content": content_blocks})
    return messages


class UnconfiguredSupportProvider:
    """Honest provider used when no live LLM provider is configured."""

    async def generate_raw_json(self, request: SupportLLMRequest) -> dict[str, Any]:
        """Raise unavailability when no provider is configured."""
        raise SupportRuntimeError(
            SupportErrorCode.PROVIDER_UNAVAILABLE,
            retryable=True,
            locale=request.preferred_language,
        )

    async def generate_support_turn(self, request: SupportLLMRequest) -> SupportLLMResponse:
        raise SupportRuntimeError(
            SupportErrorCode.PROVIDER_UNAVAILABLE,
            retryable=True,
            locale=request.preferred_language,
        )


class OpenAICompatibleSupportProvider:
    """Server-side HTTP adapter for Gemini / OpenAI-compatible JSON chat endpoints."""

    def __init__(self, settings: AiSupportSettings, *, provider_label: str | None = None) -> None:
        self._settings = settings
        self.provider_label = provider_label or (
            "gemini" if settings.provider == "gemini" else "openai_compatible"
        )

    async def generate_raw_json(self, request: SupportLLMRequest) -> dict[str, Any]:
        """Run a multimodal or text JSON completion and return the parsed JSON object."""
        if not self._settings.api_key or self._settings.model == "unconfigured":
            logger.warning("Primary %s provider missing API key or model.", self.provider_label)
            raise SupportRuntimeError(
                SupportErrorCode.PROVIDER_UNAVAILABLE,
                retryable=True,
                locale=request.preferred_language,
            )

        payload = {
            "model": self._settings.model,
            "messages": _build_chat_messages(request, ollama_mode=False),
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        }
        url = f"{self._settings.effective_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._settings.api_key}",
            "Content-Type": "application/json",
        }

        last_exc: Exception | None = None
        for attempt in range(self._settings.max_provider_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self._settings.timeout_seconds) as client:
                    resp = await client.post(url, headers=headers, json=payload)
            except httpx.TimeoutException as exc:
                last_exc = exc
                continue
            except httpx.HTTPError as exc:
                raise SupportRuntimeError(
                    SupportErrorCode.PROVIDER_UNAVAILABLE,
                    retryable=True,
                    locale=request.preferred_language,
                ) from exc

            if resp.status_code == 429 or resp.status_code >= 500:
                logger.warning(
                    "Primary %s provider transient HTTP %s on attempt %s: %s",
                    self.provider_label,
                    resp.status_code,
                    attempt + 1,
                    resp.text[:200],
                )
                last_exc = SupportRuntimeError(
                    SupportErrorCode.PROVIDER_UNAVAILABLE,
                    detail=(f"{self.provider_label} returned temporary HTTP {resp.status_code}."),
                    retryable=True,
                    locale=request.preferred_language,
                )
                if attempt < self._settings.max_provider_retries:
                    await asyncio.sleep(0.6 * (attempt + 1))
                continue
            if resp.status_code in {401, 403}:
                logger.warning(
                    "Primary %s provider rejected credentials (HTTP %s).",
                    self.provider_label,
                    resp.status_code,
                )
                raise SupportRuntimeError(
                    SupportErrorCode.PROVIDER_UNAVAILABLE,
                    detail=(
                        f"{self.provider_label} rejected API credentials (HTTP {resp.status_code})."
                    ),
                    retryable=True,
                    locale=request.preferred_language,
                )
            if resp.status_code != 200:
                logger.warning(
                    "Primary %s provider error HTTP %s (model=%s): %s",
                    self.provider_label,
                    resp.status_code,
                    self._settings.model,
                    resp.text[:240],
                )
                raise SupportRuntimeError(
                    SupportErrorCode.PROVIDER_UNAVAILABLE,
                    detail=(
                        f"{self.provider_label} model '{self._settings.model}' returned "
                        f"HTTP {resp.status_code}."
                    ),
                    retryable=False,
                    locale=request.preferred_language,
                )

            try:
                body = resp.json()
                raw_content = body["choices"][0]["message"]["content"]
                return _extract_json_object(raw_content)
            except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
                logger.warning(
                    "Primary %s provider invalid JSON response: %s",
                    self.provider_label,
                    exc,
                )
                raise SupportRuntimeError(
                    SupportErrorCode.INVALID_PROVIDER_RESPONSE,
                    detail=f"{self.provider_label} returned an invalid response structure.",
                    retryable=False,
                    locale=request.preferred_language,
                ) from exc

        raise SupportRuntimeError(
            SupportErrorCode.PROVIDER_TIMEOUT
            if isinstance(last_exc, httpx.TimeoutException)
            else SupportErrorCode.PROVIDER_UNAVAILABLE,
            detail=(
                f"{self.provider_label} timed out after waiting for a response."
                if isinstance(last_exc, httpx.TimeoutException)
                else str(last_exc)
            ),
            retryable=True,
            locale=request.preferred_language,
        )

    async def generate_support_turn(self, request: SupportLLMRequest) -> SupportLLMResponse:
        parsed_json = await self.generate_raw_json(request)
        try:
            return SupportLLMResponse.model_validate(parsed_json)
        except ValidationError as exc:
            logger.warning(
                "Primary %s provider response failed schema validation: %s",
                self.provider_label,
                exc,
            )
            raise SupportRuntimeError(
                SupportErrorCode.INVALID_PROVIDER_RESPONSE,
                detail=f"{self.provider_label} returned an invalid response structure.",
                retryable=False,
                locale=request.preferred_language,
            ) from exc


def _parse_param_billions(param_size: str | None) -> float:
    if not param_size:
        return 0.0
    m = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([BMK])\s*$", str(param_size).upper())
    if not m:
        return 0.0
    val = float(m.group(1))
    unit = m.group(2)
    if unit == "M":
        return val / 1000.0
    if unit == "K":
        return val / 1_000_000.0
    return val


def is_eligible_local_ollama_model(
    tag_entry: dict[str, Any],
    show_info: dict[str, Any] | None = None,
) -> bool:
    """Return True iff the model is local, non-cloud, and supports chat/completion."""
    name = str(tag_entry.get("name") or tag_entry.get("model") or "").strip().lower()
    if not name or ":cloud" in name or "-cloud" in name:
        return False
    if tag_entry.get("remote_model") or tag_entry.get("remote_host"):
        return False

    caps_raw = (show_info or {}).get("capabilities") or tag_entry.get("capabilities") or []
    caps = {str(c).lower() for c in caps_raw}
    if caps:
        if "completion" not in caps and "chat" not in caps:
            return False
    else:
        if any(hint in name for hint in _EMBEDDING_NAME_HINTS):
            return False

    return True


def select_best_ollama_model(
    tags: list[dict[str, Any]],
    show_map: dict[str, dict[str, Any]] | None = None,
    *,
    preferred: str = "auto",
) -> str | None:
    """Deterministically select a compatible local Ollama model without downloading."""
    show_lookup = show_map or {}
    eligible: list[tuple[tuple[int, float, str], str]] = []
    for entry in tags:
        name = str(entry.get("name") or entry.get("model") or "").strip()
        if not name:
            continue
        info = show_lookup.get(name)
        if not is_eligible_local_ollama_model(entry, info):
            continue
        if preferred and preferred != "auto":
            if name == preferred:
                return name
            continue

        caps_raw = (info or {}).get("capabilities") or entry.get("capabilities") or []
        caps = {str(c).lower() for c in caps_raw}
        has_tools = 1 if "tools" in caps else 0
        details = entry.get("details") or (info or {}).get("details") or {}
        params_b = _parse_param_billions(details.get("parameter_size"))
        # Prefer 2B-14B local models for laptop latency & structured JSON reliability
        sweet_spot = 1 if 1.5 <= params_b <= 14.0 else 0
        score = (has_tools * 10 + sweet_spot * 5, -abs(params_b - 4.0), name)
        eligible.append((score, name))

    if preferred and preferred != "auto":
        return None
    if not eligible:
        return None
    eligible.sort(key=lambda item: item[0], reverse=True)
    return eligible[0][1]


class OllamaSupportProvider:
    """Local Ollama fallback adapter using /api/tags, /api/show, and /api/chat."""

    def __init__(self, settings: AiSupportSettings) -> None:
        self._settings = settings
        self.last_selected_model: str | None = None

    async def discover_and_select_model(self, client: httpx.AsyncClient) -> str:
        base = self._settings.ollama_base_url.rstrip("/")
        tags_resp = await client.get(f"{base}/api/tags")
        if tags_resp.status_code != 200:
            raise SupportRuntimeError(SupportErrorCode.PROVIDER_UNAVAILABLE, retryable=True)
        tags = tags_resp.json().get("models") or []
        show_map: dict[str, dict[str, Any]] = {}
        for entry in tags:
            name = str(entry.get("name") or entry.get("model") or "").strip()
            if not name:
                continue
            try:
                show_resp = await client.post(f"{base}/api/show", json={"name": name})
                if show_resp.status_code == 200:
                    show_map[name] = show_resp.json()
            except httpx.HTTPError:
                continue

        selected = select_best_ollama_model(
            tags,
            show_map,
            preferred=self._settings.ollama_model,
        )
        if not selected:
            raise SupportRuntimeError(SupportErrorCode.PROVIDER_UNAVAILABLE, retryable=True)
        self.last_selected_model = selected
        return selected

    async def generate_raw_json(self, request: SupportLLMRequest) -> dict[str, Any]:
        """Run a multimodal or text JSON completion via local Ollama /api/chat."""
        base = self._settings.ollama_base_url.rstrip("/")
        try:
            async with httpx.AsyncClient(timeout=self._settings.ollama_timeout_seconds) as client:
                model_name = await self.discover_and_select_model(client)
                payload = {
                    "model": model_name,
                    "messages": _build_chat_messages(request, ollama_mode=True),
                    "stream": False,
                    "format": "json",
                    "options": {"temperature": 0.2, "num_predict": 800},
                }
                resp = await client.post(f"{base}/api/chat", json=payload)
        except httpx.TimeoutException as exc:
            raise SupportRuntimeError(
                SupportErrorCode.PROVIDER_TIMEOUT,
                retryable=True,
                locale=request.preferred_language,
            ) from exc
        except httpx.HTTPError as exc:
            raise SupportRuntimeError(
                SupportErrorCode.PROVIDER_UNAVAILABLE,
                retryable=True,
                locale=request.preferred_language,
            ) from exc

        if resp.status_code != 200:
            raise SupportRuntimeError(
                SupportErrorCode.PROVIDER_UNAVAILABLE,
                retryable=True,
                locale=request.preferred_language,
            )

        try:
            body = resp.json()
            raw_content = body["message"]["content"]
            return _extract_json_object(raw_content)
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            raise SupportRuntimeError(
                SupportErrorCode.INVALID_PROVIDER_RESPONSE,
                retryable=False,
                locale=request.preferred_language,
            ) from exc

    async def generate_support_turn(self, request: SupportLLMRequest) -> SupportLLMResponse:
        parsed_json = await self.generate_raw_json(request)
        try:
            return SupportLLMResponse.model_validate(parsed_json)
        except ValidationError as exc:
            raise SupportRuntimeError(
                SupportErrorCode.INVALID_PROVIDER_RESPONSE,
                retryable=False,
                locale=request.preferred_language,
            ) from exc


class ProviderCircuitBreaker:
    """Bounded circuit breaker avoiding repeated waits on an unavailable primary provider."""

    def __init__(self, *, failure_threshold: int = 2, cooldown_seconds: float = 30.0) -> None:
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self.consecutive_failures = 0
        self.opened_at: float | None = None

    @property
    def state(self) -> str:
        if self.opened_at is None:
            return "closed"
        if (time.monotonic() - self.opened_at) >= self.cooldown_seconds:
            return "half_open"
        return "open"

    def allow_primary(self) -> bool:
        return self.state in {"closed", "half_open"}

    def record_success(self) -> None:
        self.consecutive_failures = 0
        self.opened_at = None

    def record_failure(self) -> None:
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.failure_threshold:
            self.opened_at = time.monotonic()


class FailoverSupportProvider:
    """Primary-with-automatic-fallback provider (Gemini -> Ollama) with circuit breaker."""

    def __init__(
        self,
        *,
        primary: OpenAICompatibleSupportProvider,
        fallback: OllamaSupportProvider | None,
        primary_model: str,
        circuit_breaker: ProviderCircuitBreaker | None = None,
    ) -> None:
        self._primary = primary
        self._fallback = fallback
        self._primary_model = primary_model
        self._breaker = circuit_breaker or ProviderCircuitBreaker()

    async def generate_support_turn_with_meta(
        self, request: SupportLLMRequest
    ) -> ProviderTurnResult:
        if self._breaker.allow_primary():
            try:
                res = await self._primary.generate_support_turn(request)
                self._breaker.record_success()
                return ProviderTurnResult(
                    response=res,
                    provider_used=self._primary.provider_label,
                    model_used=self._primary_model,
                    fallback_used=False,
                )
            except SupportRuntimeError as exc:
                if exc.code == SupportErrorCode.INVALID_PROVIDER_RESPONSE:
                    raise
                self._breaker.record_failure()
                if self._fallback is None:
                    raise
        elif self._fallback is None:
            raise SupportRuntimeError(
                SupportErrorCode.PROVIDER_UNAVAILABLE,
                retryable=True,
                locale=request.preferred_language,
            )

        res = await self._fallback.generate_support_turn(request)
        return ProviderTurnResult(
            response=res,
            provider_used="ollama",
            model_used=self._fallback.last_selected_model or "ollama",
            fallback_used=True,
        )

    async def generate_raw_json(self, request: SupportLLMRequest) -> dict[str, Any]:
        """Run a raw JSON call using the primary provider with circuit-broken Ollama fallback."""
        if self._breaker.allow_primary():
            try:
                res = await self._primary.generate_raw_json(request)
                self._breaker.record_success()
                return res
            except SupportRuntimeError as exc:
                if exc.code == SupportErrorCode.INVALID_PROVIDER_RESPONSE:
                    raise
                self._breaker.record_failure()
                if self._fallback is None:
                    raise
        elif self._fallback is None:
            raise SupportRuntimeError(
                SupportErrorCode.PROVIDER_UNAVAILABLE,
                retryable=True,
                locale=request.preferred_language,
            )

        return await self._fallback.generate_raw_json(request)

    async def generate_support_turn(self, request: SupportLLMRequest) -> SupportLLMResponse:
        turn = await self.generate_support_turn_with_meta(request)
        return turn.response

    def health_snapshot(self) -> dict[str, Any]:
        return {
            "primary_provider": self._primary.provider_label,
            "primary_model": self._primary_model,
            "primary_circuit_state": self._breaker.state,
            "fallback_enabled": self._fallback is not None,
            "ollama_selected_model": self._fallback.last_selected_model if self._fallback else None,
        }


class FakeSupportProvider:
    """Deterministic test fake supporting dynamic handlers, timeouts, and malformed payloads."""

    def __init__(
        self,
        responder: Any | None = None,
        *,
        raw_json_responder: Any | None = None,
        delay_seconds: float = 0.0,
        raise_error: SupportRuntimeError | None = None,
        return_malformed: bool = False,
    ) -> None:
        self._responder = responder
        self._raw_json_responder = raw_json_responder
        self._delay_seconds = delay_seconds
        self._raise_error = raise_error
        self._return_malformed = return_malformed
        self.calls: list[SupportLLMRequest] = []
        self.raw_calls: list[SupportLLMRequest] = []

    async def generate_raw_json(self, request: SupportLLMRequest) -> dict[str, Any]:
        self.raw_calls.append(request)
        if self._delay_seconds > 0:
            await asyncio.sleep(self._delay_seconds)
        if self._raise_error is not None:
            raise self._raise_error
        if self._return_malformed:
            raise SupportRuntimeError(
                SupportErrorCode.INVALID_PROVIDER_RESPONSE,
                retryable=False,
                locale=request.preferred_language,
            )
        if self._raw_json_responder is not None:
            res = self._raw_json_responder(request)
            if isinstance(res, dict):
                return res
        return {
            "attachment_purpose": "evidence_image" if request.images else "document",
            "visual_summary": (
                f"Inspected {len(request.images)} attached image(s): "
                + ", ".join(img.filename for img in request.images)
                if request.images
                else ""
            ),
            "detected_text": [],
            "suspected_category": None,
            "suspected_severity": None,
            "key_observations": [],
        }

    async def generate_support_turn(self, request: SupportLLMRequest) -> SupportLLMResponse:
        self.calls.append(request)
        if self._delay_seconds > 0:
            await asyncio.sleep(self._delay_seconds)
        if self._raise_error is not None:
            raise self._raise_error
        if self._return_malformed:
            raise SupportRuntimeError(
                SupportErrorCode.INVALID_PROVIDER_RESPONSE,
                retryable=False,
                locale=request.preferred_language,
            )
        if self._responder is not None:
            res = self._responder(request)
            if isinstance(res, SupportLLMResponse):
                return res
            return SupportLLMResponse.model_validate(res)

        return SupportLLMResponse(
            intent="support.general_help",
            confidence_band="high",
            clarification_needed=False,
            reply=(
                "I can help you navigate LokSuno, explain grievance statuses, or guide you to "
                "the standard submission form."
            ),
            language=request.preferred_language,
            suggested_topic_ids=["submit_grievance", "public_track"],
        )


def create_support_provider(settings: AiSupportSettings) -> SupportLLMProvider:
    """Instantiate the configured server-side SupportLLMProvider."""
    if settings.provider in {"gemini", "openai_compatible"}:
        primary = OpenAICompatibleSupportProvider(
            settings,
            provider_label="gemini" if settings.provider == "gemini" else "openai_compatible",
        )
        fallback = OllamaSupportProvider(settings) if settings.fallback_enabled else None
        breaker = ProviderCircuitBreaker(
            failure_threshold=settings.circuit_breaker_failure_threshold,
            cooldown_seconds=settings.circuit_breaker_cooldown_seconds,
        )
        return FailoverSupportProvider(
            primary=primary,
            fallback=fallback,
            primary_model=settings.model,
            circuit_breaker=breaker,
        )
    if settings.provider == "ollama":
        return OllamaSupportProvider(settings)
    if settings.provider == "fake":
        return FakeSupportProvider()
    return UnconfiguredSupportProvider()
