"""Supabase Auth JWT verification for LokSuno API routes."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx
import jwt
from fastapi import Depends, Header, HTTPException, status
from jwt import InvalidTokenError, PyJWKClient

from app.core.config import Settings, get_settings

_JWKS_CLIENTS: dict[str, PyJWKClient] = {}
_JWKS_LOCK = threading.Lock()


@dataclass(frozen=True)
class AuthenticatedCitizen:
    """Verified Supabase citizen identity extracted from a valid access token."""

    user_id: uuid.UUID
    email: str | None


def _get_jwk_client(jwks_url: str) -> PyJWKClient:
    with _JWKS_LOCK:
        client = _JWKS_CLIENTS.get(jwks_url)
        if client is None:
            client = PyJWKClient(jwks_url, cache_jwk_set=True, lifespan=300, timeout=10)
            _JWKS_CLIENTS[jwks_url] = client
        return client


def _unauthorized(detail: str = "Authentication required.") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _validate_project_identity(settings: Settings) -> tuple[str, str]:
    if not settings.supabase_url:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase authentication endpoint is not configured.",
        )
    base_url = settings.supabase_url.rstrip("/")
    parsed = urlparse(base_url)
    host = parsed.hostname or ""
    if settings.supabase_project_ref and host.endswith(".supabase.co"):
        url_ref = host.split(".")[0]
        if url_ref != settings.supabase_project_ref:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Supabase project configuration mismatch.",
            )
    return base_url, f"{base_url}/auth/v1"


def _verify_via_auth_server(
    token: str,
    base_url: str,
    publishable_key: str | None,
) -> AuthenticatedCitizen:
    if not publishable_key:
        raise _unauthorized("Invalid authentication token.")
    try:
        resp = httpx.get(
            f"{base_url}/auth/v1/user",
            headers={
                "apikey": publishable_key,
                "Authorization": f"Bearer {token}",
            },
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication verification service temporarily unavailable.",
        ) from exc

    if resp.status_code in {401, 403}:
        raise _unauthorized("Invalid or expired session token.")
    if resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication verification service temporarily unavailable.",
        )

    payload = resp.json()
    sub_raw = payload.get("id")
    if not sub_raw:
        raise _unauthorized("Invalid authentication payload.")
    try:
        user_id = uuid.UUID(str(sub_raw))
    except ValueError as exc:
        raise _unauthorized("Invalid subject identifier.") from exc

    email = payload.get("email")
    return AuthenticatedCitizen(
        user_id=user_id,
        email=str(email).strip().lower() if email else None,
    )


def verify_supabase_access_token(
    token: str,
    settings: Settings,
) -> AuthenticatedCitizen:
    """Cryptographically verify a Supabase Auth JWT via JWKS or Auth server fallback."""
    base_url, expected_issuer = _validate_project_identity(settings)

    try:
        header = jwt.get_unverified_header(token)
    except InvalidTokenError as exc:
        raise _unauthorized("Malformed authentication token.") from exc

    alg = str(header.get("alg") or "")
    if alg in {"ES256", "RS256", "EdDSA"}:
        jwks_url = f"{expected_issuer}/.well-known/jwks.json"
        jwk_client = _get_jwk_client(jwks_url)
        try:
            signing_key = jwk_client.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=[alg],
                audience="authenticated",
                issuer=expected_issuer,
                leeway=60,
                options={"require": ["exp", "sub", "iss", "aud"]},
            )
        except InvalidTokenError as exc:
            raise _unauthorized("Invalid or expired session token.") from exc
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Unable to retrieve authentication signing keys.",
            ) from exc

        try:
            user_id = uuid.UUID(str(claims["sub"]))
        except (KeyError, ValueError) as exc:
            raise _unauthorized("Invalid token subject.") from exc

        email = claims.get("email")
        return AuthenticatedCitizen(
            user_id=user_id,
            email=str(email).strip().lower() if email else None,
        )

    if alg == "HS256":
        return _verify_via_auth_server(token, base_url, settings.supabase_publishable_key)

    raise _unauthorized("Unsupported token signing algorithm.")


def get_current_citizen(
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedCitizen:
    """FastAPI dependency extracting and verifying the Bearer citizen token."""
    if not authorization:
        raise _unauthorized("Missing Authorization header.")
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise _unauthorized("Invalid Authorization scheme.")
    return verify_supabase_access_token(parts[1].strip(), settings)


def get_citizen_bearer_token(
    authorization: str | None = Header(default=None),
) -> str:
    """Extract raw citizen Bearer JWT after route authentication dependency verification."""
    if not authorization:
        raise _unauthorized("Missing Authorization header.")
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise _unauthorized("Invalid Authorization scheme.")
    return parts[1].strip()
