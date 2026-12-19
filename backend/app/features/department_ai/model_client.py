"""Model provider client supporting real structured tool-calling, timeouts & typed errors."""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import httpx

from app.core.config import Settings

ModelErrorCode = Literal[
    "PROVIDER_UNCONFIGURED",
    "PROVIDER_TIMEOUT",
    "PROVIDER_UNAVAILABLE",
    "MALFORMED_MODEL_RESPONSE",
    "UNSUPPORTED_PROVIDER",
]


class ModelRuntimeError(RuntimeError):
    """Typed model failure avoiding any fabricated fallback text."""

    def __init__(
        self,
        code: ModelErrorCode,
        detail: str,
        *,
        status_code: int = 502,
        retryable: bool = False,
    ) -> None:
        super().__init__(detail)
        self.code: ModelErrorCode = code
        self.detail = detail
        self.status_code = status_code
        self.retryable = retryable


@dataclass(frozen=True)
class ToolSchemaSpec:
    name: str
    description: str
    parameters_schema: dict[str, Any]


@dataclass(frozen=True)
class ModelToolCall:
    call_id: str
    tool_name: str
    arguments: dict[str, Any]
    thought_signature: str | None = None
    has_provider_call_id: bool = False


@dataclass(frozen=True)
class ModelTurnMessage:
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    tool_calls: list[ModelToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
    tool_name: str | None = None
    images: list[tuple[str, str]] = field(default_factory=list)


@dataclass(frozen=True)
class ModelTurnResponse:
    text: str | None
    tool_calls: list[ModelToolCall] = field(default_factory=list)
    needs_user_input: bool = False
    finish_reason: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


def estimate_turn_tokens(messages: list[ModelTurnMessage], response: ModelTurnResponse) -> int:
    """Return provider-reported total tokens, or a conservative char/4 estimate when omitted."""
    reported = int(getattr(response, "total_tokens", 0) or 0)
    if reported > 0:
        return reported
    reported_sum = int(getattr(response, "prompt_tokens", 0) or 0) + int(
        getattr(response, "completion_tokens", 0) or 0
    )
    if reported_sum > 0:
        return reported_sum
    in_chars = sum(len(m.content or "") for m in messages)
    out_chars = len(response.text or "") + sum(
        len(tc.tool_name) + len(json.dumps(tc.arguments, default=str)) for tc in response.tool_calls
    )
    return max(1, (in_chars + out_chars + 3) // 4)


class DepartmentModelTransport(Protocol):
    """Protocol for model providers (real HTTP runtime or isolated test transport)."""

    def complete_turn(
        self,
        *,
        provider: str,
        model: str,
        temperature: float,
        messages: list[ModelTurnMessage],
        tools: list[ToolSchemaSpec],
        timeout_seconds: float,
        max_tokens: int,
    ) -> ModelTurnResponse: ...


def _resolve_provider_api_key(settings: Settings, provider: str) -> str | None:
    if provider == "google_gemini":
        if settings.gemini_api_key and settings.gemini_api_key.strip():
            return settings.gemini_api_key.strip()
        if settings.llm_provider.strip().lower() in {"gemini", "google_gemini"}:
            return settings.llm_api_key.strip() if settings.llm_api_key else None
        return None
    if provider == "openai_compatible":
        if settings.openai_api_key and settings.openai_api_key.strip():
            return settings.openai_api_key.strip()
        if settings.llm_provider.strip().lower() in {"openai", "openai_compatible"}:
            return settings.llm_api_key.strip() if settings.llm_api_key else None
        return None
    if provider == "anthropic":
        if settings.anthropic_api_key and settings.anthropic_api_key.strip():
            return settings.anthropic_api_key.strip()
        if settings.llm_provider.strip().lower() == "anthropic":
            return settings.llm_api_key.strip() if settings.llm_api_key else None
        return None
    if provider == "local_vllm":
        return settings.llm_api_key.strip() if settings.llm_api_key else "local-vllm"
    return None


class HttpxDepartmentModelTransport:
    """Real HTTP transport for Gemini, OpenAI-compatible, Anthropic, and local vLLM tool calling."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def complete_turn(
        self,
        *,
        provider: str,
        model: str,
        temperature: float,
        messages: list[ModelTurnMessage],
        tools: list[ToolSchemaSpec],
        timeout_seconds: float,
        max_tokens: int,
    ) -> ModelTurnResponse:
        cleaned_provider = provider.strip().lower()
        api_key = _resolve_provider_api_key(self._settings, cleaned_provider)
        if cleaned_provider == "local_vllm" and not (
            self._settings.local_vllm_base_url and self._settings.local_vllm_base_url.strip()
        ):
            raise ModelRuntimeError(
                "PROVIDER_UNCONFIGURED",
                "LOCAL_VLLM_BASE_URL is not configured on the server.",
                status_code=503,
            )
        if cleaned_provider != "local_vllm" and not api_key:
            raise ModelRuntimeError(
                "PROVIDER_UNCONFIGURED",
                f"No server API credentials configured for model provider '{provider}'.",
                status_code=503,
            )

        max_attempts = max(1, min(self._settings.llm_max_retries, 2) + 1)
        deadline = time.monotonic() + max(1.0, timeout_seconds)
        last_err: ModelRuntimeError | None = None

        for attempt in range(1, max_attempts + 1):
            remaining = deadline - time.monotonic()
            if remaining <= 0.25:
                break
            call_timeout = min(timeout_seconds, remaining)
            try:
                if cleaned_provider == "google_gemini":
                    return self._call_gemini(
                        api_key=api_key or "",
                        model=model,
                        temperature=temperature,
                        messages=messages,
                        tools=tools,
                        timeout_seconds=call_timeout,
                        max_tokens=max_tokens,
                    )
                if cleaned_provider in {"openai_compatible", "local_vllm"}:
                    base_url = (
                        self._settings.local_vllm_base_url.strip()
                        if cleaned_provider == "local_vllm" and self._settings.local_vllm_base_url
                        else self._settings.openai_base_url.strip()
                    )
                    return self._call_openai_compatible(
                        base_url=base_url,
                        api_key=api_key or "",
                        model=model,
                        temperature=temperature,
                        messages=messages,
                        tools=tools,
                        timeout_seconds=call_timeout,
                        max_tokens=max_tokens,
                    )
                if cleaned_provider == "anthropic":
                    return self._call_anthropic(
                        api_key=api_key or "",
                        model=model,
                        temperature=temperature,
                        messages=messages,
                        tools=tools,
                        timeout_seconds=call_timeout,
                        max_tokens=max_tokens,
                    )
                raise ModelRuntimeError(
                    "UNSUPPORTED_PROVIDER",
                    f"Model provider '{provider}' is not supported.",
                    status_code=422,
                )
            except ModelRuntimeError as exc:
                last_err = exc
                if not exc.retryable or attempt >= max_attempts:
                    raise
                time.sleep(min(0.25 * attempt, 0.75))

        if last_err is not None:
            raise last_err
        raise ModelRuntimeError(
            "PROVIDER_TIMEOUT",
            f"Model call exceeded timeout budget ({timeout_seconds:.1f}s).",
            status_code=504,
            retryable=True,
        )

    @staticmethod
    def _post_json(
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, Any],
        timeout_seconds: float,
        provider_label: str,
    ) -> dict[str, Any]:
        try:
            resp = httpx.post(url, headers=headers, json=payload, timeout=timeout_seconds)
        except httpx.TimeoutException as exc:
            raise ModelRuntimeError(
                "PROVIDER_TIMEOUT",
                f"{provider_label} timed out after {timeout_seconds:.1f}s.",
                status_code=504,
                retryable=True,
            ) from exc
        except httpx.HTTPError as exc:
            raise ModelRuntimeError(
                "PROVIDER_UNAVAILABLE",
                f"{provider_label} connection failed: {exc}",
                status_code=503,
                retryable=True,
            ) from exc

        if resp.status_code == 429 or resp.status_code >= 500:
            raise ModelRuntimeError(
                "PROVIDER_UNAVAILABLE",
                f"{provider_label} returned temporary HTTP {resp.status_code}.",
                status_code=503,
                retryable=True,
            )
        if resp.status_code in {401, 403}:
            raise ModelRuntimeError(
                "PROVIDER_UNAVAILABLE",
                f"{provider_label} rejected credentials (HTTP {resp.status_code}).",
                status_code=503,
                retryable=False,
            )
        if resp.status_code != 200:
            upstream_msg = ""
            try:
                err_json = resp.json()
                if isinstance(err_json, dict) and isinstance(err_json.get("error"), dict):
                    upstream_msg = str(err_json["error"].get("message") or "").strip()[:240]
            except Exception:
                upstream_msg = ""
            suffix = f" ({upstream_msg})" if upstream_msg else ""
            raise ModelRuntimeError(
                "PROVIDER_UNAVAILABLE",
                f"{provider_label} returned HTTP {resp.status_code}{suffix}.",
                status_code=502,
                retryable=False,
            )
        try:
            data = resp.json()
        except json.JSONDecodeError as exc:
            raise ModelRuntimeError(
                "MALFORMED_MODEL_RESPONSE",
                f"{provider_label} returned non-JSON response payload.",
                status_code=502,
                retryable=False,
            ) from exc
        if not isinstance(data, dict):
            raise ModelRuntimeError(
                "MALFORMED_MODEL_RESPONSE",
                f"{provider_label} response root must be a JSON object.",
                status_code=502,
                retryable=False,
            )
        return data

    @staticmethod
    def _sanitize_gemini_schema(schema: Any) -> dict[str, Any]:
        if not isinstance(schema, dict):
            return {"type": "object", "properties": {}}
        out: dict[str, Any] = {}
        if "anyOf" in schema and isinstance(schema["anyOf"], list):
            non_null = [
                opt
                for opt in schema["anyOf"]
                if not (isinstance(opt, dict) and opt.get("type") == "null")
            ]
            if len(non_null) == 1 and isinstance(non_null[0], dict):
                out.update(HttpxDepartmentModelTransport._sanitize_gemini_schema(non_null[0]))
                if len(non_null) < len(schema["anyOf"]):
                    out["nullable"] = True
            else:
                out["type"] = "string"
        for key in ("type", "description", "enum"):
            if key in schema and key not in out:
                out[key] = schema[key]
        if "properties" in schema and isinstance(schema["properties"], dict):
            out["properties"] = {
                str(k): HttpxDepartmentModelTransport._sanitize_gemini_schema(v)
                for k, v in schema["properties"].items()
            }
        if "items" in schema and isinstance(schema["items"], dict):
            out["items"] = HttpxDepartmentModelTransport._sanitize_gemini_schema(schema["items"])
        if "required" in schema and isinstance(schema["required"], list):
            out["required"] = [str(r) for r in schema["required"]]
        if "type" not in out:
            out["type"] = "object" if "properties" in out else "string"
        return out

    def _call_gemini(
        self,
        *,
        api_key: str,
        model: str,
        temperature: float,
        messages: list[ModelTurnMessage],
        tools: list[ToolSchemaSpec],
        timeout_seconds: float,
        max_tokens: int,
    ) -> ModelTurnResponse:
        system_chunks = [m.content for m in messages if m.role == "system" and m.content]
        contents: list[dict[str, Any]] = []
        provider_call_ids: dict[str, str] = {}
        for msg in messages:
            if msg.role == "system":
                continue
            if msg.role == "user":
                user_parts: list[dict[str, Any]] = [{"text": msg.content}]
                for mime_type, b64_data in msg.images:
                    user_parts.append({"inlineData": {"mimeType": mime_type, "data": b64_data}})
                contents.append({"role": "user", "parts": user_parts})
            elif msg.role == "assistant":
                parts: list[dict[str, Any]] = []
                if msg.content:
                    parts.append({"text": msg.content})
                for tc in msg.tool_calls:
                    fc_body: dict[str, Any] = {
                        "name": tc.tool_name,
                        "args": dict(tc.arguments),
                    }
                    if tc.has_provider_call_id:
                        fc_body["id"] = tc.call_id
                        provider_call_ids[tc.call_id] = tc.call_id
                    part_entry: dict[str, Any] = {"functionCall": fc_body}
                    if tc.thought_signature:
                        part_entry["thoughtSignature"] = tc.thought_signature
                    parts.append(part_entry)
                if parts:
                    contents.append({"role": "model", "parts": parts})
            elif msg.role == "tool":
                try:
                    parsed_tool_out = json.loads(msg.content) if msg.content else {}
                except json.JSONDecodeError:
                    parsed_tool_out = {"result": msg.content}
                if not isinstance(parsed_tool_out, dict):
                    parsed_tool_out = {"result": parsed_tool_out}
                fr_body: dict[str, Any] = {
                    "name": msg.tool_name or "tool",
                    "response": parsed_tool_out,
                }
                if msg.tool_call_id and msg.tool_call_id in provider_call_ids:
                    fr_body["id"] = msg.tool_call_id
                contents.append(
                    {
                        "role": "user",
                        "parts": [{"functionResponse": fr_body}],
                    }
                )

        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }
        if system_chunks:
            body["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_chunks)}]}
        if tools:
            body["tools"] = [
                {
                    "functionDeclarations": [
                        {
                            "name": t.name,
                            "description": t.description,
                            "parameters": self._sanitize_gemini_schema(t.parameters_schema),
                        }
                        for t in tools
                    ]
                }
            ]

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        data = self._post_json(
            url,
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            payload=body,
            timeout_seconds=timeout_seconds,
            provider_label="Google Gemini",
        )

        try:
            candidate = data["candidates"][0]
            parts = candidate["content"]["parts"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ModelRuntimeError(
                "MALFORMED_MODEL_RESPONSE",
                "Google Gemini returned malformed candidate/content structure.",
                status_code=502,
            ) from exc

        text_parts: list[str] = []
        tool_calls: list[ModelToolCall] = []
        for part in parts:
            if not isinstance(part, dict):
                continue
            if "text" in part and isinstance(part["text"], str):
                text_parts.append(part["text"])
            if "functionCall" in part:
                fc = part["functionCall"]
                if not isinstance(fc, dict) or not isinstance(fc.get("name"), str):
                    raise ModelRuntimeError(
                        "MALFORMED_MODEL_RESPONSE",
                        "Google Gemini returned malformed functionCall part.",
                        status_code=502,
                    )
                args = fc.get("args") or {}
                if not isinstance(args, dict):
                    raise ModelRuntimeError(
                        "MALFORMED_MODEL_RESPONSE",
                        "Google Gemini functionCall args must be an object.",
                        status_code=502,
                    )
                raw_id = fc.get("id")
                thought_sig = part.get("thoughtSignature")
                tool_calls.append(
                    ModelToolCall(
                        call_id=str(raw_id) if raw_id else f"call_{uuid.uuid4().hex[:12]}",
                        tool_name=fc["name"],
                        arguments=args,
                        thought_signature=str(thought_sig) if thought_sig else None,
                        has_provider_call_id=bool(raw_id),
                    )
                )

        combined_text = "\n".join(p.strip() for p in text_parts if p.strip()) or None
        if combined_text is None and not tool_calls:
            raise ModelRuntimeError(
                "MALFORMED_MODEL_RESPONSE",
                "Google Gemini returned neither assistant text nor a tool call.",
                status_code=502,
            )
        usage = data.get("usageMetadata") if isinstance(data.get("usageMetadata"), dict) else {}
        prompt_tokens = int(usage.get("promptTokenCount") or 0)
        completion_tokens = int(usage.get("candidatesTokenCount") or 0)
        total_tokens = int(usage.get("totalTokenCount") or (prompt_tokens + completion_tokens))
        return ModelTurnResponse(
            text=combined_text,
            tool_calls=tool_calls,
            finish_reason=candidate.get("finishReason"),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
        )

    def _call_openai_compatible(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        temperature: float,
        messages: list[ModelTurnMessage],
        tools: list[ToolSchemaSpec],
        timeout_seconds: float,
        max_tokens: int,
    ) -> ModelTurnResponse:
        oai_messages: list[dict[str, Any]] = []
        for msg in messages:
            if msg.role == "assistant" and msg.tool_calls:
                oai_messages.append(
                    {
                        "role": "assistant",
                        "content": msg.content or None,
                        "tool_calls": [
                            {
                                "id": tc.call_id,
                                "type": "function",
                                "function": {
                                    "name": tc.tool_name,
                                    "arguments": json.dumps(tc.arguments),
                                },
                            }
                            for tc in msg.tool_calls
                        ],
                    }
                )
            elif msg.role == "tool":
                oai_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": msg.tool_call_id or "call_unknown",
                        "content": msg.content,
                    }
                )
            else:
                if msg.role == "user" and msg.images:
                    oai_content: list[dict[str, Any]] = [{"type": "text", "text": msg.content}]
                    for mime_type, b64_data in msg.images:
                        oai_content.append(
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:{mime_type};base64,{b64_data}"},
                            }
                        )
                    oai_messages.append({"role": "user", "content": oai_content})
                else:
                    oai_messages.append({"role": msg.role, "content": msg.content})

        body: dict[str, Any] = {
            "model": model,
            "messages": oai_messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters_schema,
                    },
                }
                for t in tools
            ]
            body["tool_choice"] = "auto"

        url = f"{base_url.rstrip('/')}/chat/completions"
        data = self._post_json(
            url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            payload=body,
            timeout_seconds=timeout_seconds,
            provider_label="OpenAI-compatible endpoint",
        )

        try:
            choice = data["choices"][0]
            msg_obj = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ModelRuntimeError(
                "MALFORMED_MODEL_RESPONSE",
                "OpenAI-compatible endpoint returned malformed choice/message payload.",
                status_code=502,
            ) from exc

        tool_calls: list[ModelToolCall] = []
        for tc in msg_obj.get("tool_calls") or []:
            try:
                fn = tc["function"]
                raw_args = fn.get("arguments", "{}")
                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                if not isinstance(parsed_args, dict):
                    raise ValueError("arguments must be JSON object")
                tool_calls.append(
                    ModelToolCall(
                        call_id=str(tc.get("id") or f"call_{uuid.uuid4().hex[:12]}"),
                        tool_name=str(fn["name"]),
                        arguments=parsed_args,
                    )
                )
            except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
                raise ModelRuntimeError(
                    "MALFORMED_MODEL_RESPONSE",
                    "Model emitted invalid JSON tool call arguments.",
                    status_code=502,
                ) from exc

        text = msg_obj.get("content")
        cleaned_text = text.strip() if isinstance(text, str) and text.strip() else None
        if cleaned_text is None and not tool_calls:
            raise ModelRuntimeError(
                "MALFORMED_MODEL_RESPONSE",
                "Model returned neither content nor tool calls.",
                status_code=502,
            )
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        prompt_tokens = int(usage.get("prompt_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or 0)
        total_tokens = int(usage.get("total_tokens") or (prompt_tokens + completion_tokens))
        return ModelTurnResponse(
            text=cleaned_text,
            tool_calls=tool_calls,
            finish_reason=choice.get("finish_reason"),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
        )

    def _call_anthropic(
        self,
        *,
        api_key: str,
        model: str,
        temperature: float,
        messages: list[ModelTurnMessage],
        tools: list[ToolSchemaSpec],
        timeout_seconds: float,
        max_tokens: int,
    ) -> ModelTurnResponse:
        system_chunks = [m.content for m in messages if m.role == "system" and m.content]
        ant_messages: list[dict[str, Any]] = []
        for msg in messages:
            if msg.role == "system":
                continue
            if msg.role == "user":
                ant_messages.append({"role": "user", "content": msg.content})
            elif msg.role == "assistant":
                blocks: list[dict[str, Any]] = []
                if msg.content:
                    blocks.append({"type": "text", "text": msg.content})
                for tc in msg.tool_calls:
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": tc.call_id,
                            "name": tc.tool_name,
                            "input": dict(tc.arguments),
                        }
                    )
                ant_messages.append({"role": "assistant", "content": blocks})
            elif msg.role == "tool":
                ant_messages.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": msg.tool_call_id or "call_unknown",
                                "content": msg.content,
                            }
                        ],
                    }
                )

        body: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": ant_messages,
        }
        if system_chunks:
            body["system"] = "\n\n".join(system_chunks)
        if tools:
            body["tools"] = [
                {
                    "name": t.name,
                    "description": t.description,
                    "input_schema": t.parameters_schema,
                }
                for t in tools
            ]

        data = self._post_json(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            payload=body,
            timeout_seconds=timeout_seconds,
            provider_label="Anthropic Claude",
        )
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise ModelRuntimeError(
                "MALFORMED_MODEL_RESPONSE",
                "Anthropic returned malformed content block list.",
                status_code=502,
            )

        text_parts: list[str] = []
        tool_calls: list[ModelToolCall] = []
        for blk in blocks:
            if not isinstance(blk, dict):
                continue
            if blk.get("type") == "text" and isinstance(blk.get("text"), str):
                text_parts.append(blk["text"])
            elif blk.get("type") == "tool_use":
                if not isinstance(blk.get("name"), str) or not isinstance(blk.get("input"), dict):
                    raise ModelRuntimeError(
                        "MALFORMED_MODEL_RESPONSE",
                        "Anthropic returned malformed tool_use block.",
                        status_code=502,
                    )
                tool_calls.append(
                    ModelToolCall(
                        call_id=str(blk.get("id") or f"call_{uuid.uuid4().hex[:12]}"),
                        tool_name=blk["name"],
                        arguments=blk["input"],
                    )
                )

        cleaned = "\n".join(p.strip() for p in text_parts if p.strip()) or None
        if cleaned is None and not tool_calls:
            raise ModelRuntimeError(
                "MALFORMED_MODEL_RESPONSE",
                "Anthropic returned neither text nor tool_use.",
                status_code=502,
            )
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        prompt_tokens = int(usage.get("input_tokens") or 0)
        completion_tokens = int(usage.get("output_tokens") or 0)
        total_tokens = prompt_tokens + completion_tokens
        return ModelTurnResponse(
            text=cleaned,
            tool_calls=tool_calls,
            finish_reason=data.get("stop_reason"),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
        )
