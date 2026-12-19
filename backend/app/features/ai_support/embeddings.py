"""Configurable embedding-provider interface for A02 Citizen Knowledge RAG."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import httpx

from app.features.ai_support.config import AiSupportSettings
from app.features.ai_support.errors import SupportErrorCode, SupportRuntimeError


@dataclass(frozen=True)
class EmbeddingVector:
    """Embedding vector tagged with its exact model/version/dimension space."""

    values: list[float]
    model_name: str
    model_version: str
    dimensions: int


class SupportEmbeddingProvider(Protocol):
    """Protocol for embedding providers; vectors from different spaces are never mixed."""

    model_name: str
    model_version: str

    async def embed_texts(self, texts: list[str]) -> list[EmbeddingVector]:
        """Generate embedding vectors or raise SupportRuntimeError."""


class UnavailableEmbeddingProvider:
    """Honest fallback when no embedding provider is configured or reachable."""

    model_name = "none"
    model_version = "0"

    async def embed_texts(self, texts: list[str]) -> list[EmbeddingVector]:
        raise SupportRuntimeError(SupportErrorCode.PROVIDER_UNAVAILABLE, retryable=True)


class GeminiEmbeddingProvider:
    """Gemini REST embedding adapter using backend-only API key."""

    def __init__(
        self,
        api_key: str,
        *,
        model_name: str = "text-embedding-004",
        model_version: str = "v1beta",
        timeout_seconds: float = 10.0,
    ) -> None:
        self._api_key = api_key
        self.model_name = model_name
        self.model_version = model_version
        self._timeout_seconds = timeout_seconds

    async def embed_texts(self, texts: list[str]) -> list[EmbeddingVector]:
        if not self._api_key or not texts:
            raise SupportRuntimeError(SupportErrorCode.PROVIDER_UNAVAILABLE, retryable=True)
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model_name}:embedContent"
        )
        results: list[EmbeddingVector] = []
        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                for text in texts:
                    resp = await client.post(
                        url,
                        headers={"x-goog-api-key": self._api_key},
                        json={"content": {"parts": [{"text": text}]}},
                    )
                    if resp.status_code != 200:
                        raise SupportRuntimeError(
                            SupportErrorCode.PROVIDER_UNAVAILABLE,
                            retryable=True,
                        )
                    values = resp.json().get("embedding", {}).get("values")
                    if not isinstance(values, list) or not values:
                        raise SupportRuntimeError(
                            SupportErrorCode.INVALID_PROVIDER_RESPONSE,
                            retryable=False,
                        )
                    vec = [float(x) for x in values]
                    results.append(
                        EmbeddingVector(
                            values=vec,
                            model_name=self.model_name,
                            model_version=self.model_version,
                            dimensions=len(vec),
                        )
                    )
        except httpx.HTTPError as exc:
            raise SupportRuntimeError(
                SupportErrorCode.PROVIDER_UNAVAILABLE,
                retryable=True,
            ) from exc
        return results


class OllamaEmbeddingProvider:
    """Local Ollama embedding adapter (only when an embedding model is explicitly selected)."""

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:11434",
        model_name: str,
        model_version: str = "local",
        timeout_seconds: float = 10.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self.model_name = model_name
        self.model_version = model_version
        self._timeout_seconds = timeout_seconds

    async def embed_texts(self, texts: list[str]) -> list[EmbeddingVector]:
        if not self.model_name or not texts:
            raise SupportRuntimeError(SupportErrorCode.PROVIDER_UNAVAILABLE, retryable=True)
        results: list[EmbeddingVector] = []
        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                for text in texts:
                    resp = await client.post(
                        f"{self._base_url}/api/embeddings",
                        json={"model": self.model_name, "prompt": text},
                    )
                    if resp.status_code != 200:
                        raise SupportRuntimeError(
                            SupportErrorCode.PROVIDER_UNAVAILABLE,
                            retryable=True,
                        )
                    values = resp.json().get("embedding")
                    if not isinstance(values, list) or not values:
                        raise SupportRuntimeError(
                            SupportErrorCode.INVALID_PROVIDER_RESPONSE,
                            retryable=False,
                        )
                    vec = [float(x) for x in values]
                    results.append(
                        EmbeddingVector(
                            values=vec,
                            model_name=self.model_name,
                            model_version=self.model_version,
                            dimensions=len(vec),
                        )
                    )
        except httpx.HTTPError as exc:
            raise SupportRuntimeError(
                SupportErrorCode.PROVIDER_UNAVAILABLE,
                retryable=True,
            ) from exc
        return results


def create_embedding_provider(
    settings: AiSupportSettings,
    *,
    ollama_embedding_model: str | None = None,
) -> SupportEmbeddingProvider:
    """Prefer Gemini embeddings when Gemini API key is configured; never download models."""
    if settings.provider == "gemini" and settings.api_key:
        return GeminiEmbeddingProvider(
            settings.api_key,
            timeout_seconds=settings.timeout_seconds,
        )
    if ollama_embedding_model:
        return OllamaEmbeddingProvider(
            base_url=settings.ollama_base_url,
            model_name=ollama_embedding_model,
            timeout_seconds=settings.ollama_timeout_seconds,
        )
    return UnavailableEmbeddingProvider()
