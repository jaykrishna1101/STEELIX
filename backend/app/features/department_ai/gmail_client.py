"""Gmail OAuth + REST API client, RFC 2822 builder, loop/spoof checks, and token sealing.

Ported safety patterns from OpenMausBot / Ylar
(`server/email/client.ts` & `server/email/service.ts`)
under Apache License 2.0 (Copyright 2026 Milind Soni and OpenMausBot contributors):
- Secret-redacting EmailError taxonomy without raw upstream error leakage.
- Bounded attachment names & text payloads (MAX_TEXT_CHARS, send byte budget).
- Strict RFC 3834 / auto-reply / self-send loop guards.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import time
import urllib.parse
import uuid
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import parseaddr
from typing import Any, Literal, Protocol

import httpx
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings
from app.features.ai_case.guardrails import redact_secrets

GMAIL_SCOPES = (
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.modify",
)
MAX_TEXT_CHARS = 8000
MAX_OUTBOUND_ATTACHMENTS = 5

EmailErrorCode = Literal[
    "oauth_not_configured",
    "token_revoked",
    "history_expired",
    "rate_limited",
    "provider_unavailable",
    "invalid_request",
    "send_uncertain",
]

_CONTROL_CHAR_RE = re.compile(r"[\r\n\x00-\x1f\x7f]+")
_DOMAIN_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class EmailError(RuntimeError):
    """Sanitized Gmail client/service error preserving structured retry & UI codes."""

    def __init__(self, code: EmailErrorCode, message: str, *, status_code: int | None = None):
        super().__init__(redact_secrets(message)[:400])
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True)
class GmailOAuthTokens:
    access_token: str
    refresh_token: str
    scope: str
    token_type: str = "Bearer"
    expires_at_epoch: int = 0


@dataclass(frozen=True)
class GmailAttachmentMeta:
    provider_attachment_id: str | None
    filename: str
    declared_mime_type: str | None
    size_bytes: int
    inline_bytes: bytes | None = None


@dataclass(frozen=True)
class GmailMessageDetail:
    provider_message_id: str
    provider_thread_id: str | None
    rfc822_message_id: str | None
    in_reply_to: str | None
    references: str | None
    sender_email: str
    sender_name: str | None
    reply_to_email: str | None
    subject: str
    body_text: str
    headers: dict[str, str] = field(default_factory=dict)
    internal_date_ms: int | None = None
    history_id: str | None = None
    attachments: list[GmailAttachmentMeta] = field(default_factory=list)


@dataclass(frozen=True)
class GmailHistoryResult:
    history_id: str
    added_message_ids: list[str]
    next_page_token: str | None = None


@dataclass(frozen=True)
class GmailWatchResult:
    history_id: str
    expiration_ms: int
    resource_id: str | None = None


@dataclass(frozen=True)
class GmailSendResult:
    provider_message_id: str
    provider_thread_id: str | None = None


def _derive_fernet_key(settings: Settings) -> bytes:
    """Derive a deterministic Fernet key from configuration, failing closed in production."""
    raw = (settings.department_secret_master_key or "").strip()
    if not raw:
        if settings.app_env == "production":
            raise EmailError(
                "oauth_not_configured",
                "DEPARTMENT_SECRET_MASTER_KEY is required in production to seal OAuth tokens.",
            )
        seed = (
            getattr(settings, "supabase_secret_key", None)
            or getattr(settings, "gmail_oauth_client_secret", None)
            or "loksuno-dev-mailbox-seal-key-do-not-use-prod"
        ).strip()
        raw = f"loksuno-mailbox-key:{seed}"
    digest = hashlib.sha256(raw.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def seal_token_bundle(tokens: GmailOAuthTokens, settings: Settings) -> str:
    """Encrypt OAuth access & refresh tokens for server-only persistence."""
    fernet = Fernet(_derive_fernet_key(settings))
    payload = json.dumps(
        {
            "access_token": tokens.access_token,
            "refresh_token": tokens.refresh_token,
            "scope": tokens.scope,
            "token_type": tokens.token_type,
            "expires_at_epoch": tokens.expires_at_epoch,
        }
    ).encode("utf-8")
    return fernet.encrypt(payload).decode("ascii")


def unseal_token_bundle(sealed: str, settings: Settings) -> GmailOAuthTokens:
    """Decrypt server-stored OAuth token bundle."""
    fernet = Fernet(_derive_fernet_key(settings))
    try:
        raw = fernet.decrypt(sealed.encode("ascii"))
        data = json.loads(raw.decode("utf-8"))
    except (InvalidToken, ValueError, KeyError) as exc:
        raise EmailError("token_revoked", "Stored OAuth token bundle cannot be decrypted.") from exc
    return GmailOAuthTokens(
        access_token=str(data["access_token"]),
        refresh_token=str(data.get("refresh_token") or ""),
        scope=str(data.get("scope") or ""),
        token_type=str(data.get("token_type") or "Bearer"),
        expires_at_epoch=int(data.get("expires_at_epoch") or 0),
    )


def hash_opaque_token(raw_token: str) -> str:
    """Hash OAuth CSRF states and single-use citizen claim tokens with SHA-256."""
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def safe_header_value(value: str, *, max_len: int = 240) -> str:
    """Strip CR/LF and control characters from header fields (port of Ylar safeHeaderValue)."""
    return _CONTROL_CHAR_RE.sub(" ", (value or "").strip())[:max_len]


def safe_attachment_name(name: str | None) -> str:
    """Bound and sanitize display attachment filenames (port of Ylar safeAttachmentName)."""
    base = _CONTROL_CHAR_RE.sub("_", (name or "attachment").split("/")[-1].split("\\")[-1]).strip()
    return (base or "attachment")[:160]


def detect_auto_reply_or_loop(
    headers: dict[str, str],
    *,
    sender_email: str,
    mailbox_email: str | None,
) -> tuple[bool, str | None]:
    """Identify RFC 3834 auto-replies, bounces, and self-sent loops before creating grievances."""
    norm = {k.strip().lower(): v.strip() for k, v in headers.items()}
    clean_sender = sender_email.strip().lower()
    if mailbox_email and clean_sender == mailbox_email.strip().lower():
        return True, "self_sender_loop"

    auto_sub = norm.get("auto-submitted", "").lower()
    if auto_sub and auto_sub != "no":
        return True, f"auto_submitted:{auto_sub[:40]}"

    precedence = norm.get("precedence", "").lower()
    if precedence in {"bulk", "junk", "list", "auto_reply"}:
        return True, f"precedence:{precedence}"

    if norm.get("x-autoreply") or norm.get("x-autorespond"):
        return True, "x_autoreply"

    suppress = norm.get("x-auto-response-suppress", "").lower()
    if suppress and any(tok in suppress for tok in ("all", "dr", "autoreply")):
        return True, "x_auto_response_suppress"

    return_path = norm.get("return-path", "").strip()
    if return_path == "<>":
        return True, "null_return_path_dsn"

    local_part = clean_sender.split("@", 1)[0]
    if local_part in {"mailer-daemon", "postmaster"}:
        return True, f"system_daemon:{local_part}"

    content_type = norm.get("content-type", "").lower()
    if "multipart/report" in content_type and "delivery-status" in content_type:
        return True, "dsn_delivery_status"

    return False, None


def inspect_sender_authentication(
    headers: dict[str, str],
    *,
    sender_email: str,
    reply_to_email: str | None,
) -> tuple[bool, str]:
    """Inspect Authentication-Results headers for explicit SPF/DKIM/DMARC failures."""
    norm = {k.strip().lower(): v.strip() for k, v in headers.items()}
    auth_results = norm.get("authentication-results", "")
    lower_auth = auth_results.lower()

    failures: list[str] = []
    for mechanism in ("spf", "dkim", "dmarc"):
        if re.search(rf"\b{mechanism}=(fail|softfail|permerror|temperror)\b", lower_auth):
            failures.append(f"{mechanism}_failed")

    if reply_to_email and "@" in sender_email and "@" in reply_to_email:
        from_domain = sender_email.rsplit("@", 1)[1].strip().lower()
        reply_domain = reply_to_email.rsplit("@", 1)[1].strip().lower()
        if from_domain != reply_domain:
            failures.append("reply_to_domain_mismatch")

    suspect = len(failures) > 0
    summary = (
        ",".join(failures)
        if failures
        else (auth_results[:180] if auth_results else "authentication_results_absent")
    )
    return suspect, summary


def build_rfc2822_raw_email(
    *,
    from_email: str,
    to_email: str,
    subject: str,
    body_text: str,
    rfc822_message_id: str,
    in_reply_to: str | None = None,
    references_header: str | None = None,
    max_bytes: int = 10 * 1024 * 1024,
) -> str:
    """Build base64url-encoded RFC 2822 payload enforcing CR/LF safety and byte budget."""
    clean_to = safe_header_value(to_email, max_len=320)
    clean_from = safe_header_value(from_email, max_len=320)
    if not _DOMAIN_EMAIL_RE.match(clean_to):
        raise EmailError("invalid_request", "Recipient email address is invalid.")
    if not _DOMAIN_EMAIL_RE.match(clean_from):
        raise EmailError("invalid_request", "Mailbox sender email address is invalid.")

    msg = EmailMessage()
    msg["From"] = clean_from
    msg["To"] = clean_to
    msg["Subject"] = safe_header_value(subject, max_len=240)
    msg["Message-ID"] = safe_header_value(rfc822_message_id, max_len=240)
    if in_reply_to:
        msg["In-Reply-To"] = safe_header_value(in_reply_to, max_len=240)
    if references_header:
        msg["References"] = safe_header_value(references_header, max_len=500)
    msg.set_content((body_text or "").strip()[:MAX_TEXT_CHARS])

    raw_bytes = msg.as_bytes()
    if len(raw_bytes) > max_bytes:
        raise EmailError("invalid_request", "Outbound message exceeds configured send budget.")
    return base64.urlsafe_b64encode(raw_bytes).decode("ascii")


class GmailTransport(Protocol):
    """Protocol abstracting Gmail OAuth & REST API operations cleanly for testability."""

    def is_oauth_configured(self) -> bool: ...

    def build_oauth_authorize_url(self, *, state: str, redirect_uri: str | None = None) -> str: ...

    def exchange_oauth_code(
        self, *, code: str, redirect_uri: str | None = None
    ) -> GmailOAuthTokens: ...

    def refresh_access_token(self, *, refresh_token: str) -> GmailOAuthTokens: ...

    def revoke_token(self, *, token: str) -> None: ...

    def get_profile_email(self, *, access_token: str) -> str: ...

    def watch_mailbox(
        self, *, access_token: str, topic_name: str, label_ids: tuple[str, ...] = ("INBOX",)
    ) -> GmailWatchResult: ...

    def list_history(
        self,
        *,
        access_token: str,
        start_history_id: str,
        page_token: str | None = None,
        max_results: int = 50,
    ) -> GmailHistoryResult: ...

    def list_recent_message_ids(
        self, *, access_token: str, max_results: int = 25, query: str | None = None
    ) -> tuple[list[str], str | None]: ...

    def get_message(self, *, access_token: str, message_id: str) -> GmailMessageDetail: ...

    def get_attachment(
        self, *, access_token: str, message_id: str, attachment_id: str
    ) -> bytes: ...

    def send_message(
        self, *, access_token: str, raw_base64url: str, thread_id: str | None = None
    ) -> GmailSendResult: ...

    def find_sent_by_rfc822_id(
        self, *, access_token: str, rfc822_message_id: str
    ) -> GmailSendResult | None: ...


class HttpxGmailTransport:
    """Official Gmail REST v1 & Google OAuth2 HTTP transport."""

    def __init__(self, settings: Settings, *, timeout_seconds: float = 15.0) -> None:
        self._settings = settings
        self._timeout = timeout_seconds

    def is_oauth_configured(self) -> bool:
        return bool(
            (self._settings.gmail_oauth_client_id or "").strip()
            and (self._settings.gmail_oauth_client_secret or "").strip()
        )

    def _require_oauth_creds(self, redirect_uri: str | None = None) -> tuple[str, str, str]:
        cid = (self._settings.gmail_oauth_client_id or "").strip()
        csec = (self._settings.gmail_oauth_client_secret or "").strip()
        redir = (redirect_uri or self._settings.gmail_oauth_redirect_uri or "").strip()
        if not cid or not csec or not redir:
            raise EmailError(
                "oauth_not_configured",
                "Gmail OAuth client ID, client secret, and redirect URI must be configured on the "
                "server.",
            )
        return cid, csec, redir

    def build_oauth_authorize_url(self, *, state: str, redirect_uri: str | None = None) -> str:
        cid, _, redir = self._require_oauth_creds(redirect_uri)
        params = {
            "client_id": cid,
            "redirect_uri": redir,
            "response_type": "code",
            "scope": " ".join(GMAIL_SCOPES),
            "access_type": "offline",
            "prompt": "consent select_account",
            "state": state,
        }
        return f"https://accounts.google.com/o/oauth2/v2/auth?{urllib.parse.urlencode(params)}"

    def exchange_oauth_code(
        self, *, code: str, redirect_uri: str | None = None
    ) -> GmailOAuthTokens:
        cid, csec, redir = self._require_oauth_creds(redirect_uri)
        resp = self._post_form(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": cid,
                "client_secret": csec,
                "redirect_uri": redir,
                "grant_type": "authorization_code",
            },
        )
        return GmailOAuthTokens(
            access_token=str(resp["access_token"]),
            refresh_token=str(resp.get("refresh_token") or ""),
            scope=str(resp.get("scope") or " ".join(GMAIL_SCOPES)),
            token_type=str(resp.get("token_type") or "Bearer"),
            expires_at_epoch=int(time.time()) + int(resp.get("expires_in") or 3600),
        )

    def refresh_access_token(self, *, refresh_token: str) -> GmailOAuthTokens:
        cid = (self._settings.gmail_oauth_client_id or "").strip()
        csec = (self._settings.gmail_oauth_client_secret or "").strip()
        if not cid or not csec or not refresh_token:
            raise EmailError(
                "token_revoked", "Gmail OAuth refresh credentials are missing or revoked."
            )
        resp = self._post_form(
            "https://oauth2.googleapis.com/token",
            data={
                "refresh_token": refresh_token,
                "client_id": cid,
                "client_secret": csec,
                "grant_type": "refresh_token",
            },
        )
        return GmailOAuthTokens(
            access_token=str(resp["access_token"]),
            refresh_token=str(resp.get("refresh_token") or refresh_token),
            scope=str(resp.get("scope") or ""),
            token_type=str(resp.get("token_type") or "Bearer"),
            expires_at_epoch=int(time.time()) + int(resp.get("expires_in") or 3600),
        )

    def revoke_token(self, *, token: str) -> None:
        if not token:
            return
        try:
            with httpx.Client(timeout=self._timeout) as client:
                client.post("https://oauth2.googleapis.com/revoke", data={"token": token})
        except httpx.HTTPError:
            # Local disconnect still revokes stored tokens safely even if Google's revoke endpoint
            # times out.
            return

    def get_profile_email(self, *, access_token: str) -> str:
        payload = self._gmail_request("GET", "/users/me/profile", access_token=access_token)
        return str(payload["emailAddress"]).strip().lower()

    def watch_mailbox(
        self, *, access_token: str, topic_name: str, label_ids: tuple[str, ...] = ("INBOX",)
    ) -> GmailWatchResult:
        payload = self._gmail_request(
            "POST",
            "/users/me/watch",
            access_token=access_token,
            json_body={
                "topicName": topic_name,
                "labelIds": list(label_ids),
                "labelFilterBehavior": "include",
            },
        )
        return GmailWatchResult(
            history_id=str(payload["historyId"]),
            expiration_ms=int(payload["expiration"]),
            resource_id=str(payload.get("resourceId")) if payload.get("resourceId") else None,
        )

    def list_history(
        self,
        *,
        access_token: str,
        start_history_id: str,
        page_token: str | None = None,
        max_results: int = 50,
    ) -> GmailHistoryResult:
        params: dict[str, Any] = {
            "startHistoryId": start_history_id,
            "historyTypes": "messageAdded",
            "maxResults": max_results,
        }
        if page_token:
            params["pageToken"] = page_token
        payload = self._gmail_request(
            "GET",
            "/users/me/history",
            access_token=access_token,
            params=params,
            allow_404_history_expired=True,
        )
        added_ids: list[str] = []
        seen: set[str] = set()
        for entry in payload.get("history", []) or []:
            for added in entry.get("messagesAdded", []) or []:
                msg = added.get("message") or {}
                mid = msg.get("id")
                if mid and mid not in seen:
                    seen.add(mid)
                    added_ids.append(str(mid))
        return GmailHistoryResult(
            history_id=str(payload.get("historyId") or start_history_id),
            added_message_ids=added_ids,
            next_page_token=payload.get("nextPageToken"),
        )

    def list_recent_message_ids(
        self, *, access_token: str, max_results: int = 25, query: str | None = None
    ) -> tuple[list[str], str | None]:
        params: dict[str, Any] = {"maxResults": max_results}
        if query:
            params["q"] = query
        else:
            params["labelIds"] = "INBOX"
        payload = self._gmail_request(
            "GET", "/users/me/messages", access_token=access_token, params=params
        )
        mids = [str(m["id"]) for m in (payload.get("messages") or []) if m.get("id")]
        profile_hid: str | None = None
        if not query:
            profile = self._gmail_request("GET", "/users/me/profile", access_token=access_token)
            profile_hid = str(profile.get("historyId")) if profile.get("historyId") else None
        return mids, profile_hid

    def list_recent_message_ids_paged(
        self,
        *,
        access_token: str,
        max_results: int = 100,
        page_token: str | None = None,
    ) -> GmailHistoryResult:
        params: dict[str, Any] = {"maxResults": max_results, "labelIds": "INBOX"}
        if page_token:
            params["pageToken"] = page_token
        payload = self._gmail_request(
            "GET", "/users/me/messages", access_token=access_token, params=params
        )
        mids = [str(m["id"]) for m in (payload.get("messages") or []) if m.get("id")]
        profile_hid: str | None = None
        if not page_token:
            profile = self._gmail_request("GET", "/users/me/profile", access_token=access_token)
            profile_hid = str(profile.get("historyId")) if profile.get("historyId") else None
        return GmailHistoryResult(
            history_id=profile_hid or "",
            added_message_ids=mids,
            next_page_token=payload.get("nextPageToken"),
        )

    def get_message(self, *, access_token: str, message_id: str) -> GmailMessageDetail:
        raw = self._gmail_request(
            "GET",
            f"/users/me/messages/{urllib.parse.quote(message_id, safe='')}",
            access_token=access_token,
            params={"format": "full"},
        )
        return parse_gmail_message_resource(raw)

    def get_attachment(self, *, access_token: str, message_id: str, attachment_id: str) -> bytes:
        payload = self._gmail_request(
            "GET",
            f"/users/me/messages/{urllib.parse.quote(message_id, safe='')}"
            f"/attachments/{urllib.parse.quote(attachment_id, safe='')}",
            access_token=access_token,
        )
        data = str(payload.get("data") or "")
        padded = data + "=" * (-len(data) % 4)
        return base64.urlsafe_b64decode(padded.encode("ascii"))

    def send_message(
        self, *, access_token: str, raw_base64url: str, thread_id: str | None = None
    ) -> GmailSendResult:
        body: dict[str, Any] = {"raw": raw_base64url}
        if thread_id:
            body["threadId"] = thread_id
        try:
            payload = self._gmail_request(
                "POST",
                "/users/me/messages/send",
                access_token=access_token,
                json_body=body,
            )
            return GmailSendResult(
                provider_message_id=str(payload["id"]),
                provider_thread_id=str(payload.get("threadId"))
                if payload.get("threadId")
                else None,
            )
        except EmailError as exc:
            if exc.code in {"provider_unavailable", "rate_limited"}:
                raise EmailError("send_uncertain", str(exc), status_code=exc.status_code) from exc
            raise

    def find_sent_by_rfc822_id(
        self, *, access_token: str, rfc822_message_id: str
    ) -> GmailSendResult | None:
        clean_id = rfc822_message_id.strip().strip("<>")
        if not clean_id:
            return None
        mids, _ = self.list_recent_message_ids(
            access_token=access_token,
            max_results=5,
            query=f"in:sent rfc822msgid:{clean_id}",
        )
        if not mids:
            return None
        detail = self.get_message(access_token=access_token, message_id=mids[0])
        return GmailSendResult(
            provider_message_id=detail.provider_message_id,
            provider_thread_id=detail.provider_thread_id,
        )

    def _post_form(self, url: str, *, data: dict[str, str]) -> dict[str, Any]:
        try:
            with httpx.Client(timeout=self._timeout) as client:
                resp = client.post(url, data=data)
        except httpx.TimeoutException as exc:
            raise EmailError("provider_unavailable", "Google OAuth endpoint timed out.") from exc
        except httpx.HTTPError as exc:
            raise EmailError(
                "provider_unavailable", f"Google OAuth transport error: {type(exc).__name__}"
            ) from exc

        if resp.status_code in {400, 401, 403}:
            raise EmailError(
                "token_revoked",
                "Google OAuth grant is invalid or revoked.",
                status_code=resp.status_code,
            )
        if resp.status_code == 429:
            raise EmailError("rate_limited", "Google OAuth rate limit exceeded.", status_code=429)
        if resp.status_code >= 500:
            raise EmailError(
                "provider_unavailable",
                "Google OAuth service is temporarily unavailable.",
                status_code=resp.status_code,
            )
        return dict(resp.json())

    def _gmail_request(
        self,
        method: str,
        path: str,
        *,
        access_token: str,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        allow_404_history_expired: bool = False,
    ) -> dict[str, Any]:
        url = f"https://gmail.googleapis.com/gmail/v1{path}"
        try:
            with httpx.Client(timeout=self._timeout) as client:
                resp = client.request(
                    method,
                    url,
                    headers={"Authorization": f"Bearer {access_token}"},
                    params=params,
                    json=json_body,
                )
        except httpx.TimeoutException as exc:
            raise EmailError("provider_unavailable", "Gmail API request timed out.") from exc
        except httpx.HTTPError as exc:
            raise EmailError(
                "provider_unavailable", f"Gmail API transport error: {type(exc).__name__}"
            ) from exc

        if resp.status_code == 404 and allow_404_history_expired:
            raise EmailError(
                "history_expired",
                "Gmail historyId cursor expired; full resync required.",
                status_code=404,
            )
        if resp.status_code == 401:
            raise EmailError(
                "token_revoked", "Gmail access token expired or revoked.", status_code=401
            )
        if resp.status_code == 403:
            raise EmailError(
                "token_revoked", "Gmail API denied permission or scope.", status_code=403
            )
        if resp.status_code == 429:
            raise EmailError("rate_limited", "Gmail API rate limit reached.", status_code=429)
        if resp.status_code >= 500:
            raise EmailError(
                "provider_unavailable",
                "Gmail service temporarily unavailable.",
                status_code=resp.status_code,
            )
        if resp.status_code >= 400:
            raise EmailError(
                "invalid_request",
                f"Gmail API rejected request (HTTP {resp.status_code}).",
                status_code=resp.status_code,
            )
        return dict(resp.json())


def parse_gmail_message_resource(raw: dict[str, Any]) -> GmailMessageDetail:
    """Parse a Gmail `messages.get?format=full` JSON resource into clean headers, body, and
    attachments.
    """
    payload = raw.get("payload") or {}
    headers: dict[str, str] = {}
    for h in payload.get("headers") or []:
        name = str(h.get("name") or "").strip()
        value = str(h.get("value") or "").strip()
        if name:
            headers[name] = value

    norm = {k.lower(): v for k, v in headers.items()}
    sender_name_raw, sender_email_raw = parseaddr(norm.get("from", ""))
    _, reply_to_raw = parseaddr(norm.get("reply-to", ""))

    text_parts: list[str] = []
    attachments: list[GmailAttachmentMeta] = []

    def _walk(part: dict[str, Any]) -> None:
        mime = str(part.get("mimeType") or "").lower()
        body = part.get("body") or {}
        filename = str(part.get("filename") or "").strip()
        att_id = body.get("attachmentId")
        data_b64 = body.get("data")
        size_val = int(body.get("size") or 0)

        if filename or att_id:
            inline_bytes = None
            if data_b64 and not att_id:
                padded = str(data_b64) + "=" * (-len(str(data_b64)) % 4)
                inline_bytes = base64.urlsafe_b64decode(padded.encode("ascii"))
            attachments.append(
                GmailAttachmentMeta(
                    provider_attachment_id=str(att_id) if att_id else None,
                    filename=safe_attachment_name(filename or "attachment"),
                    declared_mime_type=mime or None,
                    size_bytes=size_val or (len(inline_bytes) if inline_bytes else 0),
                    inline_bytes=inline_bytes,
                )
            )
        elif mime == "text/plain" and data_b64:
            padded = str(data_b64) + "=" * (-len(str(data_b64)) % 4)
            decoded = base64.urlsafe_b64decode(padded.encode("ascii")).decode(
                "utf-8", errors="replace"
            )
            text_parts.append(decoded)

        for sub in part.get("parts") or []:
            _walk(sub)

    _walk(payload)
    body_text = "\n\n".join(p.strip() for p in text_parts if p.strip())
    if not body_text:
        body_text = str(raw.get("snippet") or "")

    return GmailMessageDetail(
        provider_message_id=str(raw["id"]),
        provider_thread_id=str(raw.get("threadId")) if raw.get("threadId") else None,
        rfc822_message_id=norm.get("message-id"),
        in_reply_to=norm.get("in-reply-to"),
        references=norm.get("references"),
        sender_email=sender_email_raw.strip().lower(),
        sender_name=sender_name_raw.strip() or None,
        reply_to_email=reply_to_raw.strip().lower() or None,
        subject=safe_header_value(norm.get("subject", "(No subject)"), max_len=240),
        body_text=body_text[:MAX_TEXT_CHARS],
        headers=headers,
        internal_date_ms=int(raw["internalDate"]) if raw.get("internalDate") else None,
        history_id=str(raw.get("historyId")) if raw.get("historyId") else None,
        attachments=attachments[:MAX_OUTBOUND_ATTACHMENTS],
    )


def generate_rfc822_message_id(domain: str = "loksuno.gov.in") -> str:
    return f"<loksuno-{uuid.uuid4()}@{domain}>"
