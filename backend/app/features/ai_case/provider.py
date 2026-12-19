"""B01: B-owned LLM provider adapter with timeout, bounded retry, and typed errors."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.core.config import Settings


class CaseProviderError(RuntimeError):
    """Typed failure raised when a configured AI case provider cannot complete a request."""

    def __init__(
        self,
        code: str,
        detail: str,
        status_code: int = 503,
        retryable: bool = False,
    ) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status_code = status_code
        self.retryable = retryable


@dataclass(frozen=True)
class ProviderCompletionResult:
    content: str
    parsed: dict[str, Any]
    model_version: str
    latency_ms: int
    attempts: int


class CaseLLMTransport(Protocol):
    """Protocol for injectable LLM HTTP/SDK transports (real or test)."""

    def complete(self, system_prompt: str, user_payload: str, timeout_seconds: float) -> str: ...


def _strip_json_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _parse_json_object(raw: str) -> dict[str, Any]:
    cleaned = _strip_json_fences(raw)
    if not cleaned:
        raise CaseProviderError(
            code="MALFORMED_MODEL_RESPONSE",
            detail="Configured model returned an empty response.",
            status_code=502,
            retryable=False,
        )
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise CaseProviderError(
            code="MALFORMED_MODEL_RESPONSE",
            detail="Configured model returned invalid JSON output.",
            status_code=502,
            retryable=False,
        ) from exc
    if not isinstance(parsed, dict):
        raise CaseProviderError(
            code="MALFORMED_MODEL_RESPONSE",
            detail="Configured model output must be a JSON object.",
            status_code=502,
            retryable=False,
        )
    return parsed


class CaseProviderAdapter:
    """B-owned model adapter supporting live Gemini/OpenAI HTTP APIs without fake fallbacks."""

    def __init__(
        self,
        settings: Settings,
        transport: CaseLLMTransport | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport

    def _resolve_api_key(self) -> str:
        provider = self._settings.llm_provider.strip().lower()
        if self._settings.llm_api_key and self._settings.llm_api_key.strip():
            return self._settings.llm_api_key.strip()
        if provider in {"gemini", "google_gemini", ""} and self._settings.gemini_api_key:
            return self._settings.gemini_api_key.strip()
        if provider in {"openai", "openai_compatible"} and self._settings.openai_api_key:
            return self._settings.openai_api_key.strip()
        return ""

    @property
    def is_live_configured(self) -> bool:
        if self._transport is not None:
            return True
        provider = self._settings.llm_provider.strip().lower()
        api_key = self._resolve_api_key()
        if not api_key:
            return False
        if provider:
            return True
        return bool(self._settings.gemini_api_key and self._settings.gemini_api_key.strip())

    def complete_json(
        self,
        system_prompt: str,
        user_payload: dict[str, Any],
        *,
        images: list[tuple[str, str]] | None = None,
    ) -> ProviderCompletionResult:
        """Execute a structured JSON completion with bounded retries and strict validation."""
        start = time.perf_counter()
        if not self.is_live_configured:
            raise CaseProviderError(
                code="PROVIDER_UNCONFIGURED",
                detail="No live AI model provider or API key is configured for case operations.",
                status_code=503,
                retryable=False,
            )

        max_attempts = max(1, self._settings.llm_max_retries + 1)
        payload_str = json.dumps(user_payload, ensure_ascii=False, default=str)

        last_error: CaseProviderError | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                if self._transport is not None:
                    raw = self._transport.complete(
                        system_prompt=system_prompt,
                        user_payload=payload_str,
                        timeout_seconds=self._settings.llm_timeout_seconds,
                    )
                else:
                    raw = self._call_configured_provider(system_prompt, payload_str, images=images)
                parsed = _parse_json_object(raw)
                latency_ms = max(1, int((time.perf_counter() - start) * 1000))
                return ProviderCompletionResult(
                    content=raw,
                    parsed=parsed,
                    model_version=self._settings.llm_model or "configured-llm",
                    latency_ms=latency_ms,
                    attempts=attempt,
                )
            except CaseProviderError as exc:
                last_error = exc
                if not exc.retryable or attempt >= max_attempts:
                    raise
            except (httpx.TimeoutException, TimeoutError) as exc:
                last_error = CaseProviderError(
                    code="PROVIDER_TIMEOUT",
                    detail="AI model provider request timed out.",
                    status_code=504,
                    retryable=True,
                )
                if attempt >= max_attempts:
                    raise last_error from exc
            except httpx.HTTPStatusError as exc:
                status_code = exc.response.status_code
                retryable = status_code == 429 or status_code >= 500
                last_error = CaseProviderError(
                    code="PROVIDER_UNAVAILABLE",
                    detail=f"AI model provider returned HTTP {status_code}.",
                    status_code=503,
                    retryable=retryable,
                )
                if not retryable or attempt >= max_attempts:
                    raise last_error from exc
            except (httpx.HTTPError, RuntimeError, ValueError) as exc:
                last_error = CaseProviderError(
                    code="PROVIDER_UNAVAILABLE",
                    detail="AI model provider call failed.",
                    status_code=503,
                    retryable=True,
                )
                if attempt >= max_attempts:
                    raise last_error from exc

            time.sleep(min(0.05 * attempt, 0.2))

        raise last_error or CaseProviderError(
            code="PROVIDER_UNAVAILABLE",
            detail="AI model provider call failed after retries.",
            status_code=503,
            retryable=False,
        )

    def _call_configured_provider(
        self,
        system_prompt: str,
        payload_str: str,
        *,
        images: list[tuple[str, str]] | None = None,
    ) -> str:
        provider = self._settings.llm_provider.strip().lower()
        if not provider and self._settings.gemini_api_key:
            provider = "gemini"
        api_key = self._resolve_api_key()
        model = self._settings.llm_model or "gemini-2.5-flash"
        timeout = self._settings.llm_timeout_seconds

        if provider in {"gemini", "google_gemini"}:
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model}:generateContent?key={api_key}"
            )
            parts: list[dict[str, Any]] = [{"text": payload_str}]
            for mime_type, b64_data in images or []:
                parts.append({"inlineData": {"mimeType": mime_type, "data": b64_data}})
            resp = httpx.post(
                url,
                json={
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"role": "user", "parts": parts}],
                    "generationConfig": {"responseMimeType": "application/json"},
                },
                timeout=timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            try:
                return str(data["candidates"][0]["content"]["parts"][0]["text"])
            except (KeyError, IndexError, TypeError) as exc:
                raise CaseProviderError(
                    code="MALFORMED_MODEL_RESPONSE",
                    detail="Gemini response payload did not contain candidate text.",
                    status_code=502,
                    retryable=False,
                ) from exc

        if provider in {"openai", "openai_compatible"}:
            user_content: str | list[dict[str, Any]]
            if images:
                user_content = [{"type": "text", "text": payload_str}]
                for mime_type, b64_data in images:
                    user_content.append(
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{mime_type};base64,{b64_data}"},
                        }
                    )
            else:
                user_content = payload_str
            resp = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_content},
                    ],
                },
                timeout=timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            try:
                return str(data["choices"][0]["message"]["content"])
            except (KeyError, IndexError, TypeError) as exc:
                raise CaseProviderError(
                    code="MALFORMED_MODEL_RESPONSE",
                    detail="OpenAI response payload did not contain completion content.",
                    status_code=502,
                    retryable=False,
                ) from exc

        raise CaseProviderError(
            code="UNSUPPORTED_PROVIDER",
            detail=f"Unsupported LLM_PROVIDER: {provider}",
            status_code=503,
            retryable=False,
        )
