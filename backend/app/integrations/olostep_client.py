"""Server-side Olostep REST API v1 client for CivicResolve.

Provides SSRF-safe URL scraping (POST /v1/scrapes), structured web answers
(POST /v1/answers), and civic web search (POST /v1/searches) using httpx.
Never exposes API keys to the browser and never sends citizen PII externally.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field

from app.core.config import Settings


class OlostepError(RuntimeError):
    """Typed error raised when Olostep is unconfigured, blocked, or fails."""

    def __init__(self, message: str, *, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class OlostepScrapeResult(BaseModel):
    """Normalized response from Olostep POST /v1/scrapes."""

    url: str
    markdown_content: str = ""
    text_content: str = ""
    title: str | None = None
    provider: str = "olostep"


class OlostepAnswerResult(BaseModel):
    """Normalized response from Olostep POST /v1/answers."""

    task: str
    answer: dict[str, Any] = Field(default_factory=dict)
    raw_text: str = ""
    sources: list[str] = Field(default_factory=list)
    provider: str = "olostep"


class OlostepSearchItem(BaseModel):
    """Single result item from Olostep POST /v1/searches."""

    title: str = ""
    url: str = ""
    description: str = ""


class OlostepSearchResult(BaseModel):
    """Normalized response from Olostep POST /v1/searches."""

    query: str
    results: list[OlostepSearchItem] = Field(default_factory=list)
    provider: str = "olostep"


def validate_public_http_url(raw_url: str) -> str:
    """Validate that a target URL is a public http/https URL (blocks SSRF targets)."""
    cleaned = raw_url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise OlostepError("URL must be a valid http:// or https:// address.", status_code=422)
    host = (parsed.hostname or "").strip().lower()
    if not host or host in {"localhost", "0.0.0.0"} or host.endswith(".local"):
        raise OlostepError("Local or internal hostnames are not permitted.", status_code=422)
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise OlostepError("Private or reserved IP targets are not permitted.", status_code=422)
    except ValueError:
        # Hostname is a domain name, not a literal IP
        pass
    return cleaned


@dataclass
class OlostepClient:
    """HTTP client wrapper for Olostep REST API v1."""

    api_key: str | None
    base_url: str = "https://api.olostep.com/v1"
    timeout_seconds: float = 60.0

    @classmethod
    def from_settings(cls, settings: Settings) -> OlostepClient:
        return cls(
            api_key=(settings.olostep_api_key or "").strip() or None,
            base_url=settings.olostep_base_url.rstrip("/"),
            timeout_seconds=settings.olostep_timeout_seconds,
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            raise OlostepError(
                "Olostep API key is not configured (set OLOSTEP_API_KEY in .env).",
                status_code=503,
            )
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.post(url, headers=self._headers(), json=payload)
        except httpx.TimeoutException as exc:
            raise OlostepError("Olostep request timed out.", status_code=504) from exc
        except httpx.HTTPError as exc:
            raise OlostepError(f"Unable to reach Olostep API: {exc}", status_code=502) from exc

        if resp.status_code == 401:
            raise OlostepError("Olostep API key was rejected (HTTP 401).", status_code=502)
        if resp.status_code == 402:
            raise OlostepError("Olostep credits exhausted (HTTP 402).", status_code=502)
        if resp.status_code >= 400:
            raise OlostepError(
                f"Olostep API returned HTTP {resp.status_code}.",
                status_code=502,
            )
        data = resp.json()
        if not isinstance(data, dict):
            raise OlostepError("Unexpected response format from Olostep.", status_code=502)
        return data

    def scrape_url(
        self,
        url_to_scrape: str,
        *,
        formats: list[str] | None = None,
    ) -> OlostepScrapeResult:
        """Scrape a public URL via POST /v1/scrapes and return clean markdown/text."""
        safe_url = validate_public_http_url(url_to_scrape)
        data = self._post(
            "/scrapes",
            {
                "url_to_scrape": safe_url,
                "formats": formats or ["markdown"],
            },
        )
        result_obj = data.get("result") if isinstance(data.get("result"), dict) else data
        markdown = str(
            result_obj.get("markdown_content")
            or result_obj.get("markdown")
            or data.get("markdown_content")
            or ""
        ).strip()
        text = str(
            result_obj.get("text_content")
            or result_obj.get("text")
            or data.get("text_content")
            or ""
        ).strip()
        title_raw = result_obj.get("title") or data.get("title")
        title = str(title_raw).strip() if title_raw else None
        return OlostepScrapeResult(
            url=safe_url,
            markdown_content=markdown,
            text_content=text,
            title=title,
        )

    def answer_query(
        self,
        task: str,
        *,
        json_format: dict[str, Any] | None = None,
    ) -> OlostepAnswerResult:
        """Query Olostep POST /v1/answers for structured civic web answers & citations."""
        clean_task = task.strip()
        if len(clean_task) < 4:
            raise OlostepError("Query task must be at least 4 characters.", status_code=422)
        payload: dict[str, Any] = {"task": clean_task[:1500]}
        if json_format is not None:
            payload["json_format"] = json_format
        data = self._post("/answers", payload)
        result_obj = data.get("result") if isinstance(data.get("result"), dict) else data
        raw_ans = result_obj.get("json_content") or result_obj.get("answer") or data.get("answer")
        ans_dict: dict[str, Any] = raw_ans if isinstance(raw_ans, dict) else {}
        raw_text = (
            str(raw_ans).strip()
            if isinstance(raw_ans, str)
            else str(result_obj.get("markdown_content") or "").strip()
        )
        raw_sources = (
            result_obj.get("sources")
            or data.get("sources")
            or result_obj.get("citations")
            or []
        )
        sources = [str(s).strip() for s in raw_sources if str(s).strip()][:10]
        return OlostepAnswerResult(
            task=clean_task,
            answer=ans_dict,
            raw_text=raw_text,
            sources=sources,
        )

    def search_web(self, query: str, *, limit: int = 5) -> OlostepSearchResult:
        """Search the web via POST /v1/searches and return structured links."""
        clean_q = query.strip()
        if len(clean_q) < 3:
            raise OlostepError("Search query must be at least 3 characters.", status_code=422)
        data = self._post(
            "/searches",
            {"query": clean_q[:500], "limit": max(1, min(limit, 10))},
        )
        raw_items = data.get("results") or data.get("links") or []
        items: list[OlostepSearchItem] = []
        if isinstance(raw_items, list):
            for entry in raw_items[:10]:
                if isinstance(entry, dict):
                    items.append(
                        OlostepSearchItem(
                            title=str(entry.get("title") or "").strip(),
                            url=str(entry.get("url") or "").strip(),
                            description=str(
                                entry.get("description") or entry.get("snippet") or ""
                            ).strip(),
                        )
                    )
        return OlostepSearchResult(query=clean_q, results=items)
