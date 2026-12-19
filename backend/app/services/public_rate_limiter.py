"""Shared rate-limiting, trusted-proxy IP extraction, and structured abuse monitoring for I6."""

from __future__ import annotations

import hashlib
import logging
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from fastapi import HTTPException, Request, status

from app.core.config import Settings

security_logger = logging.getLogger("loksuno.public_security")

RATE_LIMITER_UNAVAILABLE_DETAIL = (
    "Shared public rate-limiting infrastructure is not configured. "
    "Public record API remains fail-closed to prevent scraping and abuse."
)


@dataclass(frozen=True)
class RateLimitDecision:
    """Outcome of a per-client, per-endpoint rate-limit check."""

    allowed: bool
    limit: int
    remaining: int
    retry_after_seconds: int = 0


def emit_public_security_event(
    event_type: str,
    *,
    endpoint: str,
    client_fingerprint: str,
    detail: str,
) -> None:
    """Emit a structured security/abuse log event without sensitive PII or grievance text."""
    security_logger.warning(
        "public_security_event type=%s endpoint=%s client=%s detail=%s",
        event_type,
        endpoint,
        client_fingerprint,
        detail,
    )


def extract_client_fingerprint(request: Request, settings: Settings) -> str:
    """Extract a privacy-preserving client key, ignoring untrusted proxy headers."""
    raw_ip = request.client.host if request.client and request.client.host else "unknown"
    if settings.trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for", "").strip()
        if forwarded:
            raw_ip = forwarded.split(",")[0].strip() or raw_ip
    return hashlib.sha256(raw_ip.encode("utf-8")).hexdigest()[:16]


@runtime_checkable
class PublicRateLimitProvider(Protocol):
    """Typed contract for shared multi-worker rate limiting."""

    backend_id: str

    def check_and_consume(self, client_key: str, endpoint_key: str) -> RateLimitDecision:
        """Check and consume 1 request token, or raise 429/503."""
        ...


class UnavailableSharedRateLimiter:
    """Fail-closed rate-limiter used when no shared multi-worker backend is provisioned."""

    backend_id = "unavailable"

    def check_and_consume(self, client_key: str, endpoint_key: str) -> RateLimitDecision:
        emit_public_security_event(
            "RATE_LIMITER_UNAVAILABLE",
            endpoint=endpoint_key,
            client_fingerprint=client_key,
            detail="Shared rate limiter is not active; failing closed.",
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=RATE_LIMITER_UNAVAILABLE_DETAIL,
        )


class InMemorySlidingWindowRateLimiter:
    """Single-process sliding-window rate limiter for isolated dev/test verification only."""

    backend_id = "memory_test_only"

    def __init__(self, limit_per_minute: int = 30, window_seconds: int = 60) -> None:
        self._limit = max(1, limit_per_minute)
        self._window = max(1, window_seconds)
        self._buckets: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def check_and_consume(self, client_key: str, endpoint_key: str) -> RateLimitDecision:
        now = time.monotonic()
        cutoff = now - self._window
        bucket = self._buckets[(client_key, endpoint_key)]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        if len(bucket) >= self._limit:
            retry_after = max(1, int(self._window - (now - bucket[0])) + 1)
            emit_public_security_event(
                "RATE_LIMIT_EXCEEDED",
                endpoint=endpoint_key,
                client_fingerprint=client_key,
                detail=f"limit={self._limit} retry_after={retry_after}s",
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Public API rate limit exceeded. Please wait before retrying.",
                headers={"Retry-After": str(retry_after)},
            )

        bucket.append(now)
        return RateLimitDecision(
            allowed=True,
            limit=self._limit,
            remaining=max(0, self._limit - len(bucket)),
            retry_after_seconds=0,
        )


class PostgresSharedRateLimiter:
    """Shared PostgreSQL sliding/fixed-minute rate limiter failing closed if DB is unavailable."""

    backend_id = "postgres"

    def __init__(
        self,
        settings: Settings,
        *,
        limit_per_minute: int = 30,
        window_seconds: int = 60,
    ) -> None:
        self._settings = settings
        self._limit = max(1, limit_per_minute)
        self._window = max(1, window_seconds)

    def check_and_consume(self, client_key: str, endpoint_key: str) -> RateLimitDecision:
        from app.core.database import open_backend_service_transaction

        now_epoch = int(time.time())
        window_bucket = now_epoch // self._window
        retry_after = max(1, (window_bucket + 1) * self._window - now_epoch)
        try:
            with open_backend_service_transaction(self._settings) as conn:
                row = conn.execute(
                    """
                    INSERT INTO app.public_rate_limit_windows (
                        client_key,
                        endpoint_key,
                        window_epoch,
                        request_count
                    )
                    VALUES (%s, %s, %s, 1)
                    ON CONFLICT (client_key, endpoint_key, window_epoch)
                    DO UPDATE SET request_count = app.public_rate_limit_windows.request_count + 1
                    RETURNING request_count;
                    """,
                    (client_key, endpoint_key, window_bucket),
                ).fetchone()
        except Exception as exc:
            emit_public_security_event(
                "RATE_LIMITER_UNAVAILABLE",
                endpoint=endpoint_key,
                client_fingerprint=client_key,
                detail=f"Postgres shared limiter unavailable: {type(exc).__name__}",
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=RATE_LIMITER_UNAVAILABLE_DETAIL,
            ) from exc

        count = int(row[0]) if row else 1
        if count > self._limit:
            emit_public_security_event(
                "RATE_LIMIT_EXCEEDED",
                endpoint=endpoint_key,
                client_fingerprint=client_key,
                detail=f"limit={self._limit} retry_after={retry_after}s",
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Public API rate limit exceeded. Please wait before retrying.",
                headers={"Retry-After": str(retry_after)},
            )
        return RateLimitDecision(
            allowed=True,
            limit=self._limit,
            remaining=max(0, self._limit - count),
            retry_after_seconds=0,
        )


_TEST_LIMITERS: dict[int, InMemorySlidingWindowRateLimiter] = {}


def get_public_rate_limiter(settings: Settings) -> PublicRateLimitProvider:
    """Resolve the configured rate-limiter.

    In-memory limiting is permitted only in test mode (`app_env == 'test'` and
    `public_rate_limiter_backend == 'memory'`). Production/staging can select `'postgres'`
    backed by `app.public_rate_limit_windows`; otherwise fails closed (`503`).
    """
    if settings.public_rate_limiter_backend == "memory" and settings.app_env == "test":
        limit = settings.public_rate_limit_requests_per_minute
        if limit not in _TEST_LIMITERS:
            _TEST_LIMITERS[limit] = InMemorySlidingWindowRateLimiter(limit_per_minute=limit)
        return _TEST_LIMITERS[limit]
    if settings.public_rate_limiter_backend == "postgres":
        return PostgresSharedRateLimiter(
            settings,
            limit_per_minute=settings.public_rate_limit_requests_per_minute,
        )
    return UnavailableSharedRateLimiter()
