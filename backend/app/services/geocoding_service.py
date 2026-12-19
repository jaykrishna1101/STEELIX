"""Provider-neutral geocoding abstraction, Nominatim client, global rate limiter & TTL cache.

Adapted from FixMyStreet's `FixMyStreet::Geocode`, `FixMyStreet::Geocode::OSM`, and
`FixMyStreet::App::Controller::Location` alongside Sahana Eden's `gis_base.geocode`.
Enforces OpenStreetMap Nominatim's public usage policy (<=1 req/s global rate limit,
identifiable User-Agent, contact email, explicit requests only, PII stripping, and TTL cache).
"""

from __future__ import annotations

import hashlib
import math
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any, Protocol

import httpx
from fastapi import HTTPException, status

from app.core.config import Settings
from app.schemas.citizen import (
    ForwardGeocodeResponse,
    GeocodingResultItem,
    ReverseGeocodeResponse,
)

_EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_PATTERN = re.compile(r"\b(?:\+91[\s-]?)?[6-9]\d{9}\b")
_APPROX_DISCLAIMER = (
    "Suggested address is from map data and is approximate. Please review or edit your locality."
)


class GeocodingProvider(Protocol):
    """Provider-neutral interface enabling Nominatim replacement without frontend changes."""

    provider_id: str

    def forward_geocode(
        self,
        query: str,
        *,
        limit: int = 5,
        language: str = "en",
    ) -> list[GeocodingResultItem]:
        """Convert a sanitized locality or landmark search string into normalized matches."""

    def reverse_geocode(
        self,
        latitude: float,
        longitude: float,
        *,
        language: str = "en",
    ) -> GeocodingResultItem | None:
        """Look up an approximate readable address near validated WGS84 coordinates."""


class GlobalRateLimiter:
    """Process-wide central rate limiter guaranteeing minimum spacing and Retry-After respect."""

    def __init__(
        self,
        min_interval_seconds: float = 1.0,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self._min_interval = max(0.0, float(min_interval_seconds))
        self._clock = clock
        self._sleeper = sleeper
        self._lock = threading.Lock()
        self._last_request_at: float | None = None
        self._blocked_until: float = 0.0

    def configure(self, min_interval_seconds: float) -> None:
        with self._lock:
            self._min_interval = max(0.0, float(min_interval_seconds))

    def acquire(self) -> None:
        with self._lock:
            now = self._clock()
            if now < self._blocked_until:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Geocoding service is temporarily rate-limited. Please wait and retry.",
                )
            if self._last_request_at is not None and self._min_interval > 0:
                elapsed = now - self._last_request_at
                remaining = self._min_interval - elapsed
                if remaining > 0:
                    self._sleeper(remaining)
            self._last_request_at = self._clock()

    def apply_retry_after(self, retry_after_seconds: float) -> None:
        bounded = min(max(1.0, float(retry_after_seconds)), 60.0)
        with self._lock:
            self._blocked_until = max(self._blocked_until, self._clock() + bounded)


class BoundedTTLCache:
    """Thread-safe bounded LRU cache with strict per-entry TTL expiration."""

    def __init__(
        self,
        *,
        max_entries: int = 512,
        ttl_seconds: int = 86400,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_entries = max(1, int(max_entries))
        self._ttl_seconds = max(1, int(ttl_seconds))
        self._clock = clock
        self._lock = threading.Lock()
        self._entries: OrderedDict[str, tuple[float, Any]] = OrderedDict()

    def get(self, key: str) -> Any | None:
        now = self._clock()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if now >= expires_at:
                self._entries.pop(key, None)
                return None
            self._entries.move_to_end(key)
            return value

    def set(self, key: str, value: Any) -> None:
        expires_at = self._clock() + self._ttl_seconds
        with self._lock:
            self._entries[key] = (expires_at, value)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


_GLOBAL_RATE_LIMITER = GlobalRateLimiter(min_interval_seconds=1.0)
_GEOCODING_CACHE = BoundedTTLCache(max_entries=512, ttl_seconds=86400)
_PROVIDER_REGISTRY: dict[str, Callable[[Settings, GlobalRateLimiter], GeocodingProvider]] = {}


def sanitize_geocode_query(raw_query: str) -> str:
    """Normalize search text and reject queries carrying personal emails or phone numbers."""
    collapsed = " ".join(raw_query.split()).strip()
    if len(collapsed) < 3 or len(collapsed) > 160:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Location search query must be between 3 and 160 characters.",
        )
    if _EMAIL_PATTERN.search(collapsed) or _PHONE_PATTERN.search(collapsed):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "Do not include personal email addresses or phone numbers in location search. "
                "Enter a street, landmark, or locality only."
            ),
        )
    return collapsed


def validate_wgs84_coords(latitude: float, longitude: float) -> tuple[float, float]:
    """Validate finite EPSG:4326 latitude/longitude bounds and truncate to 6 decimals."""
    if not math.isfinite(latitude) or latitude < -90.0 or latitude > 90.0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Latitude must be a finite number between -90 and 90.",
        )
    if not math.isfinite(longitude) or longitude < -180.0 or longitude > 180.0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Longitude must be a finite number between -180 and 180.",
        )
    return round(float(latitude), 6), round(float(longitude), 6)


def _extract_locality_hint(address_obj: Any) -> str | None:
    if not isinstance(address_obj, dict):
        return None
    parts: list[str] = []
    for field in ("neighbourhood", "suburb", "road", "village", "town", "city_district", "city"):
        val = address_obj.get(field)
        if isinstance(val, str) and val.strip() and val.strip() not in parts:
            parts.append(val.strip())
        if len(parts) >= 2:
            break
    return ", ".join(parts) if parts else None


def _parse_bounding_box(raw_bbox: Any) -> list[float] | None:
    if not isinstance(raw_bbox, list) or len(raw_bbox) != 4:
        return None
    try:
        vals = [float(x) for x in raw_bbox]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in vals):
        return None
    return [round(v, 6) for v in vals]


def _normalize_nominatim_entry(entry: Any, provider_id: str) -> GeocodingResultItem | None:
    if not isinstance(entry, dict):
        return None
    display_name = entry.get("display_name")
    if not isinstance(display_name, str) or not display_name.strip():
        return None
    try:
        raw_lat = float(entry["lat"])
        raw_lon = float(entry["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (math.isfinite(raw_lat) and math.isfinite(raw_lon)):
        return None
    if raw_lat < -90.0 or raw_lat > 90.0 or raw_lon < -180.0 or raw_lon > 180.0:
        return None

    cls_name = entry.get("class") or entry.get("category")
    typ_name = entry.get("type")
    place_type: str | None = None
    if isinstance(cls_name, str) and isinstance(typ_name, str) and cls_name and typ_name:
        place_type = f"{cls_name}/{typ_name}"
    elif isinstance(typ_name, str) and typ_name:
        place_type = typ_name

    importance_val: float | None = None
    raw_imp = entry.get("importance")
    if isinstance(raw_imp, int | float) and math.isfinite(float(raw_imp)):
        importance_val = round(float(raw_imp), 4)

    return GeocodingResultItem(
        provider=provider_id,
        display_address=" ".join(display_name.split()).strip(),
        locality_hint=_extract_locality_hint(entry.get("address")),
        latitude=round(raw_lat, 6),
        longitude=round(raw_lon, 6),
        bounding_box=_parse_bounding_box(entry.get("boundingbox")),
        place_type=place_type,
        importance=importance_val,
    )


class NominatimGeocodingProvider:
    """OpenStreetMap Nominatim REST client compliant with OSM Foundation usage policy."""

    provider_id = "nominatim"

    def __init__(
        self,
        settings: Settings,
        rate_limiter: GlobalRateLimiter,
        *,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._base_url = settings.geocoding_nominatim_base_url.rstrip("/")
        self._user_agent = settings.geocoding_user_agent
        self._contact_email = settings.geocoding_contact_email
        self._timeout = max(1.0, float(settings.geocoding_timeout_seconds))
        self._rate_limiter = rate_limiter
        self._client = http_client

    def _request_json(self, path: str, params: dict[str, Any], language: str) -> Any:
        self._rate_limiter.acquire()
        headers = {
            "User-Agent": self._user_agent,
            "Accept": "application/json",
            "Accept-Language": language,
        }
        try:
            if self._client is not None:
                resp = self._client.get(
                    f"{self._base_url}{path}",
                    params=params,
                    headers=headers,
                    timeout=self._timeout,
                )
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    resp = client.get(
                        f"{self._base_url}{path}",
                        params=params,
                        headers=headers,
                    )
        except httpx.TimeoutException as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Location lookup timed out. You can still type your locality manually.",
            ) from exc
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Location lookup service is unreachable right now.",
            ) from exc

        if resp.status_code == status.HTTP_429_TOO_MANY_REQUESTS:
            retry_hdr = resp.headers.get("Retry-After", "5")
            try:
                retry_sec = float(retry_hdr)
            except ValueError:
                retry_sec = 5.0
            self._rate_limiter.apply_retry_after(retry_sec)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    "Location lookup rate limit reached. Please wait a moment before trying again."
                ),
            )

        if resp.status_code >= 500:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Upstream geocoding service is temporarily unavailable.",
            )
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Location lookup rejected by upstream geocoding provider.",
            )

        try:
            return resp.json()
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Received malformed JSON from geocoding provider.",
            ) from exc

    def forward_geocode(
        self,
        query: str,
        *,
        limit: int = 5,
        language: str = "en",
    ) -> list[GeocodingResultItem]:
        params = {
            "q": query,
            "format": "jsonv2",
            "addressdetails": 1,
            "limit": max(1, min(limit, 8)),
            "countrycodes": "in",
            "viewbox": "78.25,21.75,79.75,20.55",
            "bounded": 1,
            "email": self._contact_email,
        }
        payload = self._request_json("/search", params, language)
        if not isinstance(payload, list):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Unexpected forward geocoding response structure.",
            )
        results: list[GeocodingResultItem] = []
        seen_addresses: set[str] = set()
        for raw_entry in payload:
            normalized = _normalize_nominatim_entry(raw_entry, self.provider_id)
            if normalized is None:
                continue
            dedupe_key = (
                f"{normalized.display_address.lower()}:"
                f"{normalized.latitude:.4f},{normalized.longitude:.4f}"
            )
            if dedupe_key in seen_addresses:
                continue
            seen_addresses.add(dedupe_key)
            results.append(normalized)
        return results

    def reverse_geocode(
        self,
        latitude: float,
        longitude: float,
        *,
        language: str = "en",
    ) -> GeocodingResultItem | None:
        params = {
            "format": "jsonv2",
            "lat": f"{latitude:.6f}",
            "lon": f"{longitude:.6f}",
            "zoom": 18,
            "addressdetails": 1,
            "email": self._contact_email,
        }
        payload = self._request_json("/reverse", params, language)
        if not isinstance(payload, dict):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Unexpected reverse geocoding response structure.",
            )
        if "error" in payload and not payload.get("display_name"):
            return None
        normalized = _normalize_nominatim_entry(payload, self.provider_id)
        if normalized is None:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Reverse geocoding returned malformed coordinates or address.",
            )
        return normalized


def register_geocoding_provider(
    provider_id: str,
    factory: Callable[[Settings, GlobalRateLimiter], GeocodingProvider],
) -> None:
    """Register a pluggable geocoding backend implementation."""
    _PROVIDER_REGISTRY[provider_id] = factory


def get_geocoding_provider(
    settings: Settings,
    *,
    rate_limiter: GlobalRateLimiter | None = None,
) -> GeocodingProvider:
    """Resolve the configured geocoding provider cleanly without leaking provider details."""
    limiter = rate_limiter or _GLOBAL_RATE_LIMITER
    limiter.configure(settings.geocoding_min_interval_seconds)

    key = settings.geocoding_provider.strip().lower()
    if key in _PROVIDER_REGISTRY:
        return _PROVIDER_REGISTRY[key](settings, limiter)
    if key == "nominatim":
        return NominatimGeocodingProvider(settings, limiter)
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="No active geocoding provider is currently configured.",
    )


def _hash_cache_key(prefix: str, raw_key: str) -> str:
    digest = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
    return f"{prefix}:{digest}"


def forward_geocode_address(
    query: str,
    settings: Settings,
    *,
    limit: int = 5,
    language: str = "en",
    cache: BoundedTTLCache | None = None,
    provider: GeocodingProvider | None = None,
) -> ForwardGeocodeResponse:
    """Execute explicit normalized forward geocoding with TTL caching."""
    clean_query = sanitize_geocode_query(query)
    active_cache = cache or _GEOCODING_CACHE
    active_provider = provider or get_geocoding_provider(settings)

    cache_key = _hash_cache_key(
        "fwd",
        f"{active_provider.provider_id}:{language}:{limit}:{clean_query.lower()}",
    )
    try:
        cached_hit = active_cache.get(cache_key)
    except Exception:
        cached_hit = None

    if isinstance(cached_hit, list):
        return ForwardGeocodeResponse(
            provider=active_provider.provider_id,
            query=clean_query,
            cached=True,
            results=cached_hit,
        )

    results = active_provider.forward_geocode(
        clean_query,
        limit=max(1, min(limit, 8)),
        language=language,
    )
    try:
        active_cache.set(cache_key, results)
    except Exception:
        # Cache failure must fail open cleanly without blocking address lookup.
        pass

    return ForwardGeocodeResponse(
        provider=active_provider.provider_id,
        query=clean_query,
        cached=False,
        results=results,
    )


def reverse_geocode_coordinates(
    latitude: float,
    longitude: float,
    settings: Settings,
    *,
    language: str = "en",
    cache: BoundedTTLCache | None = None,
    provider: GeocodingProvider | None = None,
) -> ReverseGeocodeResponse:
    """Execute explicit reverse geocoding for validated coordinates with TTL caching."""
    lat, lng = validate_wgs84_coords(latitude, longitude)
    active_cache = cache or _GEOCODING_CACHE
    active_provider = provider or get_geocoding_provider(settings)

    # Round reverse cache key to 5 decimals (~1.1 m) for healthy cache reuse
    cache_key = _hash_cache_key(
        "rev",
        f"{active_provider.provider_id}:{language}:{lat:.5f},{lng:.5f}",
    )
    try:
        cached_hit = active_cache.get(cache_key)
    except Exception:
        cached_hit = None

    if cached_hit is not None and isinstance(cached_hit, tuple) and len(cached_hit) == 2:
        found, item = cached_hit
        return ReverseGeocodeResponse(
            provider=active_provider.provider_id,
            latitude=lat,
            longitude=lng,
            cached=True,
            found=bool(found),
            result=item,
            disclaimer=_APPROX_DISCLAIMER,
        )

    item = active_provider.reverse_geocode(lat, lng, language=language)
    found = item is not None
    try:
        active_cache.set(cache_key, (found, item))
    except Exception:
        pass

    return ReverseGeocodeResponse(
        provider=active_provider.provider_id,
        latitude=lat,
        longitude=lng,
        cached=False,
        found=found,
        result=item,
        disclaimer=_APPROX_DISCLAIMER,
    )
