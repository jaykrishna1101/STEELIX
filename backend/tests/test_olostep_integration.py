"""Tests for Olostep REST v1 integration (client, SSRF guards, and AI Case endpoint)."""

from __future__ import annotations

import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.integrations.olostep_client import (
    OlostepClient,
    OlostepError,
    validate_public_http_url,
)
from app.main import create_app


def test_olostep_ssrf_url_validation() -> None:
    assert validate_public_http_url("https://nmcnagpur.gov.in/services") == (
        "https://nmcnagpur.gov.in/services"
    )
    for bad in (
        "ftp://example.com/file",
        "http://localhost:8000/admin",
        "http://127.0.0.1:5432/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal",
    ):
        with pytest.raises(OlostepError) as exc:
            validate_public_http_url(bad)
        assert exc.value.status_code == 422


def test_olostep_unconfigured_key_returns_503() -> None:
    client = OlostepClient(api_key=None)
    with pytest.raises(OlostepError) as exc:
        client.scrape_url("https://nmcnagpur.gov.in/")
    assert exc.value.status_code == 503


def test_olostep_scrape_and_answer_with_mock_http(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[tuple[str, dict]] = []

    def fake_post(self, url: str, *, headers=None, json=None):  # type: ignore[no-untyped-def]
        assert headers["Authorization"] == "Bearer test-olostep-key"
        captured.append((url, json))
        if url.endswith("/scrapes"):
            return httpx.Response(
                200,
                json={
                    "result": {
                        "title": "NMC Citizen Charter",
                        "markdown_content": "# Pothole Repair\nTarget SLA is 5 working days.",
                    }
                },
            )
        if url.endswith("/answers"):
            return httpx.Response(
                200,
                json={
                    "result": {
                        "json_content": {
                            "summary": "NMC repairs major potholes within 5 working days.",
                            "key_rules": ["Escalate to Executive Engineer if unresolved"],
                            "statutory_sla_hint": "5 working days",
                            "official_portal_hint": "https://nmcnagpur.gov.in",
                        },
                        "sources": ["https://nmcnagpur.gov.in/charter"],
                    }
                },
            )
        return httpx.Response(404, json={})

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    client = OlostepClient(api_key="test-olostep-key")

    scraped = client.scrape_url("https://nmcnagpur.gov.in/charter")
    assert scraped.title == "NMC Citizen Charter"
    assert "5 working days" in scraped.markdown_content

    ans = client.answer_query("What is NMC pothole repair SLA?")
    assert ans.answer["statutory_sla_hint"] == "5 working days"
    assert ans.sources == ["https://nmcnagpur.gov.in/charter"]
    assert len(captured) == 2


def test_civic_web_lookup_endpoint_returns_structured_olostep_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_post(self, url: str, *, headers=None, json=None):  # type: ignore[no-untyped-def]
        return httpx.Response(
            200,
            json={
                "result": {
                    "json_content": {
                        "summary": "MSEDCL restores streetlight feeder faults within 48 hours.",
                        "key_rules": ["Log feeder number and pole ID"],
                        "statutory_sla_hint": "48 hours",
                        "official_portal_hint": "https://www.mahadiscom.in",
                    },
                    "sources": ["https://www.mahadiscom.in/consumer-charter"],
                }
            },
        )

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    app = create_app(Settings(olostep_api_key="test-olostep-key"))
    actor = AuthenticatedCitizen(user_id=uuid.uuid4(), email="officer@example.com")
    app.dependency_overrides[get_current_citizen] = lambda: actor
    client = TestClient(app)

    resp = client.post(
        "/api/v1/ai/case/civic-web-lookup",
        json={
            "query": "Streetlight feeder fault restoration timeline",
            "department_name": "Electricity Distribution Department",
            "locality": "Wardha Road",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "olostep"
    assert body["statutory_sla_hint"] == "48 hours"
    assert body["sources"] == ["https://www.mahadiscom.in/consumer-charter"]
    assert "Category Master remains authoritative" in body["disclaimer"]
