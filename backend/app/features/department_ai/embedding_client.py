"""Configurable embedding transport using current official Gemini & OpenAI REST specs."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import httpx

from app.core.config import Settings
from app.features.department_ai.model_client import ModelRuntimeError

EmbeddingTaskType = Literal["RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY", "SEMANTIC_SIMILARITY"]


@dataclass(frozen=True)
class EmbeddingVector:
    """Normalized vector tagged with exact provider, model, version, and dimensionality."""

    values: list[float]
    provider: str
    model_name: str
    model_version: str
    dimensions: int


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute bounded cosine similarity for vectors from the same embedding space."""
    if not a or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))


class EmbeddingTransport(Protocol):
    """Protocol for synchronous server-side multilingual embedding generation."""

    provider_name: str
    model_name: str
    model_version: str
    dimensions: int

    def is_configured(self) -> bool: ...

    def embed_texts(
        self,
        texts: list[str],
        *,
        task_type: EmbeddingTaskType = "RETRIEVAL_DOCUMENT",
    ) -> list[EmbeddingVector]: ...


class ImageEmbeddingTransport(Protocol):
    """Optional image/CNN feature extractor protocol for visual similarity."""

    model_name: str
    model_version: str

    def is_configured(self) -> bool: ...

    def embed_image_bytes(self, image_bytes: bytes, *, mime_type: str) -> list[float]: ...


class HttpxEmbeddingTransport:
    """Official Gemini (`gemini-embedding-001`) and OpenAI `/embeddings` client."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        raw_prov = (settings.embedding_provider or settings.llm_provider or "").strip().lower()
        if raw_prov in {"gemini", "google_gemini", "google"}:
            self.provider_name = "google_gemini"
        elif raw_prov in {"openai", "openai_compatible"}:
            self.provider_name = "openai_compatible"
        elif (settings.embedding_api_key or settings.gemini_api_key or "").strip():
            self.provider_name = "google_gemini"
        elif (settings.openai_api_key or "").strip():
            self.provider_name = "openai_compatible"
        else:
            self.provider_name = raw_prov or "google_gemini"

        self.model_name = (settings.embedding_model or "gemini-embedding-001").strip()
        self.model_version = (settings.embedding_version or "v1beta").strip()
        self.dimensions = int(settings.embedding_dimensions or 768)

    def _resolve_api_key(self) -> str:
        explicit = (self._settings.embedding_api_key or "").strip()
        if explicit:
            return explicit
        if self.provider_name == "google_gemini":
            return (self._settings.gemini_api_key or self._settings.llm_api_key or "").strip()
        if self.provider_name == "openai_compatible":
            return (self._settings.openai_api_key or self._settings.llm_api_key or "").strip()
        return (self._settings.llm_api_key or "").strip()

    def is_configured(self) -> bool:
        return bool(self._resolve_api_key() and self.model_name)

    def embed_texts(
        self,
        texts: list[str],
        *,
        task_type: EmbeddingTaskType = "RETRIEVAL_DOCUMENT",
    ) -> list[EmbeddingVector]:
        if not texts:
            return []
        api_key = self._resolve_api_key()
        if not api_key:
            raise ModelRuntimeError(
                "MODEL_UNAVAILABLE",
                "No configured embedding provider API key is available.",
                retryable=True,
            )

        timeout = float(self._settings.embedding_timeout_seconds or 12.0)
        if self.provider_name == "google_gemini":
            return self._embed_gemini(texts, api_key=api_key, task_type=task_type, timeout=timeout)
        if self.provider_name == "openai_compatible":
            return self._embed_openai(texts, api_key=api_key, timeout=timeout)
        raise ModelRuntimeError(
            "MODEL_UNAVAILABLE",
            f"Unsupported embedding provider '{self.provider_name}'.",
            retryable=False,
        )

    def _embed_gemini(
        self,
        texts: list[str],
        *,
        api_key: str,
        task_type: EmbeddingTaskType,
        timeout: float,
    ) -> list[EmbeddingVector]:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model_name}:embedContent"
        )
        out: list[EmbeddingVector] = []
        try:
            with httpx.Client(timeout=timeout) as client:
                for text in texts:
                    body: dict[str, Any] = {
                        "model": f"models/{self.model_name}",
                        "content": {"parts": [{"text": text[:6000]}]},
                        "taskType": task_type,
                    }
                    if self.dimensions > 0 and self.model_name.startswith("gemini-embedding"):
                        body["outputDimensionality"] = self.dimensions
                    resp = client.post(url, headers={"x-goog-api-key": api_key}, json=body)
                    if resp.status_code == 429:
                        raise ModelRuntimeError(
                            "RATE_LIMITED", "Embedding quota exceeded.", retryable=True
                        )
                    if resp.status_code >= 500:
                        raise ModelRuntimeError(
                            "MODEL_UNAVAILABLE",
                            f"Gemini embedding endpoint returned HTTP {resp.status_code}.",
                            retryable=True,
                        )
                    if resp.status_code >= 400:
                        raise ModelRuntimeError(
                            "INVALID_MODEL_RESPONSE",
                            f"Gemini embedding rejected request (HTTP {resp.status_code}).",
                            retryable=False,
                        )
                    values = resp.json().get("embedding", {}).get("values")
                    if not isinstance(values, list) or not values:
                        raise ModelRuntimeError(
                            "INVALID_MODEL_RESPONSE",
                            "Gemini embedding payload lacked non-empty vector values.",
                            retryable=False,
                        )
                    vec = [float(v) for v in values]
                    out.append(
                        EmbeddingVector(
                            values=vec,
                            provider=self.provider_name,
                            model_name=self.model_name,
                            model_version=self.model_version,
                            dimensions=len(vec),
                        )
                    )
        except httpx.TimeoutException as exc:
            raise ModelRuntimeError(
                "MODEL_TIMEOUT", "Embedding request timed out.", retryable=True
            ) from exc
        except httpx.HTTPError as exc:
            raise ModelRuntimeError(
                "MODEL_UNAVAILABLE",
                f"Embedding HTTP transport failed: {type(exc).__name__}",
                retryable=True,
            ) from exc
        return out

    def _embed_openai(
        self,
        texts: list[str],
        *,
        api_key: str,
        timeout: float,
    ) -> list[EmbeddingVector]:
        base = self._settings.openai_base_url.rstrip("/")
        url = f"{base}/embeddings"
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(
                    url,
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={"model": self.model_name, "input": [t[:6000] for t in texts]},
                )
        except httpx.TimeoutException as exc:
            raise ModelRuntimeError(
                "MODEL_TIMEOUT", "OpenAI embedding request timed out.", retryable=True
            ) from exc
        except httpx.HTTPError as exc:
            raise ModelRuntimeError(
                "MODEL_UNAVAILABLE",
                f"OpenAI embedding transport failed: {type(exc).__name__}",
                retryable=True,
            ) from exc

        if resp.status_code == 429:
            raise ModelRuntimeError(
                "RATE_LIMITED", "OpenAI embedding quota exceeded.", retryable=True
            )
        if resp.status_code >= 500:
            raise ModelRuntimeError(
                "MODEL_UNAVAILABLE", "OpenAI embedding service unavailable.", retryable=True
            )
        if resp.status_code >= 400:
            raise ModelRuntimeError(
                "INVALID_MODEL_RESPONSE", f"OpenAI embedding failed (HTTP {resp.status_code})."
            )

        data = resp.json().get("data") or []
        if len(data) != len(texts):
            raise ModelRuntimeError(
                "INVALID_MODEL_RESPONSE", "Embedding count mismatch in OpenAI response."
            )
        out: list[EmbeddingVector] = []
        for entry in sorted(data, key=lambda x: int(x.get("index", 0))):
            values = entry.get("embedding")
            if not isinstance(values, list) or not values:
                raise ModelRuntimeError("INVALID_MODEL_RESPONSE", "Empty OpenAI embedding vector.")
            vec = [float(v) for v in values]
            out.append(
                EmbeddingVector(
                    values=vec,
                    provider=self.provider_name,
                    model_name=self.model_name,
                    model_version=self.model_version,
                    dimensions=len(vec),
                )
            )
        return out


class ConfiguredImageEmbeddingTransport:
    """Optional image/CNN feature transport, active only when explicitly configured."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._provider = (settings.image_embedding_provider or "").strip().lower()
        self.model_name = (settings.image_embedding_model or "").strip()
        self.model_version = "v1"

    def is_configured(self) -> bool:
        # Truthfully report False until a concrete image embedding backend is wired in
        # embed_image_bytes.
        return False

    def embed_image_bytes(self, image_bytes: bytes, *, mime_type: str) -> list[float]:
        if not self.is_configured():
            raise ModelRuntimeError(
                "MODEL_UNAVAILABLE",
                "Image/CNN similarity model is disabled or unconfigured.",
                retryable=False,
            )
        raise ModelRuntimeError(
            "MODEL_UNAVAILABLE",
            "Live multimodal image embedding endpoint requires explicit model activation.",
            retryable=False,
        )
