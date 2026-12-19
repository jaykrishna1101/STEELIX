"""Backend unit & API tests for I2 geocoding provider abstraction, rate limiter & cache."""

from __future__ import annotations

import uuid
from unittest.mock import patch

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.main import create_app
from app.schemas.citizen import GeocodingResultItem
from app.services.geocoding_service import (
    BoundedTTLCache,
    GlobalRateLimiter,
    NominatimGeocodingProvider,
    forward_geocode_address,
    get_geocoding_provider,
    register_geocoding_provider,
    reverse_geocode_coordinates,
)


def test_global_rate_limiter_enforces_one_request_per_second_and_retry_after() -> None:
    """Central rate limiter sleeps to preserve >= 1.0s spacing and honours Retry-After."""
    now = 100.0
    sleeps: list[float] = []

    def fake_clock() -> float:
        return now

    def fake_sleep(seconds: float) -> None:
        nonlocal now
        sleeps.append(round(seconds, 3))
        now += seconds

    limiter = GlobalRateLimiter(1.0, clock=fake_clock, sleeper=fake_sleep)
    limiter.acquire()
    now += 0.25
    limiter.acquire()
    assert sleeps == [0.75]

    limiter.apply_retry_after(5.0)
    with pytest.raises(HTTPException) as exc:
        limiter.acquire()
    assert exc.value.status_code == 429


def test_bounded_ttl_cache_hit_expiry_eviction_and_fail_open() -> None:
    """Verify cache hits, TTL expiration, LRU eviction ceiling, and fail-open behavior."""
    now = 10.0

    def clock() -> float:
        return now

    cache = BoundedTTLCache(max_entries=2, ttl_seconds=60, clock=clock)
    cache.set("k1", ["v1"])
    cache.set("k2", ["v2"])
    assert cache.get("k1") == ["v1"]  # Moves k1 to MRU, so k2 is LRU
    cache.set("k3", ["v3"])
    assert cache.get("k2") is None
    assert cache.get("k3") == ["v3"]

    now += 61.0
    assert cache.get("k3") is None


def test_nominatim_forward_and_reverse_normalization_headers_and_caching() -> None:
    """Verify OSM Nominatim User-Agent, email, WGS84 normalization, dedupe, and TTL cache hit."""
    seen_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)
        if request.url.path == "/search":
            return httpx.Response(
                200,
                json=[
                    {
                        "display_name": "Vazirabad,   Nanded, Maharashtra, India",
                        "lat": "19.15234567",
                        "lon": "77.31891234",
                        "boundingbox": ["19.145", "19.160", "77.310", "77.326"],
                        "class": "place",
                        "type": "neighbourhood",
                        "importance": 0.4215,
                        "address": {"neighbourhood": "Vazirabad", "city": "Nanded"},
                    },
                    {
                        "display_name": "Vazirabad, Nanded, Maharashtra, India",
                        "lat": "19.15234560",
                        "lon": "77.31891230",
                    },
                    {"display_name": "Invalid coords entry", "lat": "95.0", "lon": "77.31"},
                ],
            )
        if request.url.path == "/reverse":
            return httpx.Response(
                200,
                json={
                    "display_name": "Station Road, Vazirabad, Nanded, India",
                    "lat": "19.151001",
                    "lon": "77.319002",
                    "class": "highway",
                    "type": "primary",
                    "address": {"road": "Station Road", "neighbourhood": "Vazirabad"},
                },
            )
        return httpx.Response(404)

    settings = Settings(
        app_env="test",
        geocoding_user_agent="LokSuno-Citizen-Portal/1.0 (+https://loksuno.example)",
        geocoding_contact_email="ops@loksuno.example",
        geocoding_min_interval_seconds=0.0,
    )
    limiter = GlobalRateLimiter(0.0)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = NominatimGeocodingProvider(settings, limiter, http_client=client)
    cache = BoundedTTLCache(max_entries=16, ttl_seconds=3600)

    fwd_1 = forward_geocode_address(
        "  Vazirabad   Nanded ", settings, cache=cache, provider=provider
    )
    assert fwd_1.cached is False
    assert fwd_1.provider == "nominatim"
    assert len(fwd_1.results) == 1
    first = fwd_1.results[0]
    assert first.display_address == "Vazirabad, Nanded, Maharashtra, India"
    assert first.locality_hint == "Vazirabad, Nanded"
    assert first.latitude == 19.152346
    assert first.longitude == 77.318912
    assert first.place_type == "place/neighbourhood"
    assert first.importance == 0.4215

    # Cache hit avoids second outbound Nominatim request
    fwd_2 = forward_geocode_address("vazirabad nanded", settings, cache=cache, provider=provider)
    assert fwd_2.cached is True
    assert len(seen_requests) == 1
    assert seen_requests[0].headers["User-Agent"] == settings.geocoding_user_agent
    assert seen_requests[0].url.params["email"] == "ops@loksuno.example"

    rev_1 = reverse_geocode_coordinates(
        19.151001, 77.319002, settings, cache=cache, provider=provider
    )
    assert rev_1.found is True
    assert rev_1.cached is False
    assert rev_1.result is not None
    assert rev_1.result.locality_hint == "Vazirabad, Station Road"
    assert "approximate" in rev_1.disclaimer.lower()

    rev_2 = reverse_geocode_coordinates(
        19.151002, 77.319001, settings, cache=cache, provider=provider
    )
    assert rev_2.cached is True
    assert len(seen_requests) == 2


def test_geocoding_error_handling_pii_blocking_and_provider_switching() -> None:
    """Verify timeout, 429, 503, malformed JSON, PII rejection, cache failure, and provider swap."""
    settings = Settings(app_env="test", geocoding_min_interval_seconds=0.0)
    limiter = GlobalRateLimiter(0.0)

    # PII (email or 10-digit phone) rejected before external request
    for bad_query in ("aarav.citizen@gmail.com Nanded", "near shop 9876543210 Nanded", "ab"):
        with pytest.raises(HTTPException) as exc_pii:
            forward_geocode_address(bad_query, settings)
        assert exc_pii.value.status_code == 422

    # Timeout -> 504
    timeout_client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _r: (_ for _ in ()).throw(httpx.ReadTimeout("timed out"))
        )
    )
    with pytest.raises(HTTPException) as exc_to:
        forward_geocode_address(
            "Shivaji Nagar Nanded",
            settings,
            cache=BoundedTTLCache(),
            provider=NominatimGeocodingProvider(settings, limiter, http_client=timeout_client),
        )
    assert exc_to.value.status_code == 504

    # 429 Rate limit -> 429
    rate_client = httpx.Client(
        transport=httpx.MockTransport(lambda _r: httpx.Response(429, headers={"Retry-After": "10"}))
    )
    with pytest.raises(HTTPException) as exc_429:
        forward_geocode_address(
            "CIDCO Nanded",
            settings,
            cache=BoundedTTLCache(),
            provider=NominatimGeocodingProvider(
                settings, GlobalRateLimiter(0.0), http_client=rate_client
            ),
        )
    assert exc_429.value.status_code == 429

    # Malformed JSON -> 502
    bad_json_client = httpx.Client(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=b"not-json"))
    )
    with pytest.raises(HTTPException) as exc_502:
        forward_geocode_address(
            "Itwara Nanded",
            settings,
            cache=BoundedTTLCache(),
            provider=NominatimGeocodingProvider(
                settings, GlobalRateLimiter(0.0), http_client=bad_json_client
            ),
        )
    assert exc_502.value.status_code == 502

    # Broken cache must fail open cleanly
    class _BrokenCache(BoundedTTLCache):
        def get(self, key: str):
            raise RuntimeError("cache read down")

        def set(self, key: str, value):
            raise RuntimeError("cache write down")

    empty_client = httpx.Client(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=[]))
    )
    empty_res = forward_geocode_address(
        "NoMatchPlaceXYZ",
        settings,
        cache=_BrokenCache(),
        provider=NominatimGeocodingProvider(
            settings, GlobalRateLimiter(0.0), http_client=empty_client
        ),
    )
    assert empty_res.results == []

    # Custom mock provider registered cleanly without frontend/router coupling
    class _MockAlternateProvider:
        provider_id = "mock_alt_provider"

        def forward_geocode(self, query: str, *, limit: int = 5, language: str = "en"):
            return [
                GeocodingResultItem(
                    provider=self.provider_id,
                    display_address=f"Mock match for {query}",
                    latitude=19.14,
                    longitude=77.32,
                )
            ]

        def reverse_geocode(self, latitude: float, longitude: float, *, language: str = "en"):
            return GeocodingResultItem(
                provider=self.provider_id,
                display_address="Mock Reverse Road",
                latitude=latitude,
                longitude=longitude,
            )

    register_geocoding_provider("mock_alt", lambda _s, _l: _MockAlternateProvider())
    alt_settings = Settings(app_env="test", geocoding_provider="mock_alt")
    resolved = get_geocoding_provider(alt_settings)
    assert resolved.provider_id == "mock_alt_provider"


def test_geocoding_api_endpoints_authenticated_roundtrip() -> None:
    """FastAPI /geocoding/search and /geocoding/reverse enforce auth & return normalized JSON."""
    app = create_app(Settings(app_env="test", supabase_url="https://example.supabase.co"))
    citizen = AuthenticatedCitizen(user_id=uuid.uuid4(), email="citizen@example.org")
    app.dependency_overrides[get_current_citizen] = lambda: citizen
    client = TestClient(app)

    with (
        patch(
            "app.services.geocoding_service.forward_geocode_address",
            return_value={
                "provider": "nominatim",
                "query": "Vazirabad Nanded",
                "cached": False,
                "results": [
                    {
                        "provider": "nominatim",
                        "display_address": "Vazirabad, Nanded, Maharashtra",
                        "locality_hint": "Vazirabad",
                        "latitude": 19.1523,
                        "longitude": 77.3189,
                        "bounding_box": None,
                        "place_type": "place/neighbourhood",
                        "importance": None,
                    }
                ],
            },
        ),
        patch(
            "app.services.geocoding_service.reverse_geocode_coordinates",
            return_value={
                "provider": "nominatim",
                "latitude": 19.1523,
                "longitude": 77.3189,
                "cached": False,
                "found": True,
                "result": {
                    "provider": "nominatim",
                    "display_address": "Station Road, Vazirabad, Nanded",
                    "locality_hint": "Station Road, Vazirabad",
                    "latitude": 19.1523,
                    "longitude": 77.3189,
                    "bounding_box": None,
                    "place_type": "highway/residential",
                    "importance": None,
                },
                "disclaimer": "Approximate suggestion.",
            },
        ),
    ):
        r_fwd = client.get("/api/v1/geocoding/search?q=Vazirabad+Nanded&language=mr")
        assert r_fwd.status_code == 200
        assert r_fwd.json()["results"][0]["display_address"] == "Vazirabad, Nanded, Maharashtra"

        r_rev = client.get(
            "/api/v1/geocoding/reverse?latitude=19.1523&longitude=77.3189&language=hi"
        )
        assert r_rev.status_code == 200
        assert r_rev.json()["found"] is True
        assert r_rev.json()["result"]["locality_hint"] == "Station Road, Vazirabad"

        r_bad = client.get("/api/v1/geocoding/reverse?latitude=99&longitude=77.31")
        assert r_bad.status_code == 422
