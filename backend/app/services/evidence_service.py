"""Private Supabase Storage gateway and DB attachment orchestration for LokSuno C1.

All Storage calls authenticate exclusively via the citizen's verified Bearer JWT
paired with SUPABASE_PUBLISHABLE_KEY (no service-role key). Ownership is verified
both in PostgreSQL RLS (`app.grievances` + `app.grievance_attachments`) and
enforced by Supabase Storage RLS on `{user_id}/{grievance_id}/{uuid}.{ext}`.
"""

from __future__ import annotations

import base64
import io
import uuid
from typing import Any, Protocol
from urllib.parse import quote

import httpx
import psycopg
from fastapi import HTTPException, status
from PIL import Image, ImageOps, UnidentifiedImageError
from pypdf import PdfReader

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.schemas.citizen import EvidenceSignedUrlResponse, GrievanceAttachmentItem
from app.services.evidence_validation import EvidenceValidationError, validate_evidence_payload


class StorageGateway(Protocol):
    """Contract for private object storage backends (live Supabase or test double)."""

    def upload_object(
        self,
        *,
        bucket: str,
        object_key: str,
        data: bytes,
        content_type: str,
        citizen_token: str,
    ) -> None: ...

    def download_object(
        self,
        *,
        bucket: str,
        object_key: str,
        citizen_token: str,
    ) -> bytes: ...

    def create_signed_url(
        self,
        *,
        bucket: str,
        object_key: str,
        expires_in_seconds: int,
        citizen_token: str,
    ) -> str: ...

    def delete_object(
        self,
        *,
        bucket: str,
        object_key: str,
        citizen_token: str,
    ) -> None: ...


class SupabaseStorageGateway:
    """HTTP Storage REST client authenticating via citizen Bearer JWT (no service role)."""

    def __init__(self, settings: Settings, timeout_seconds: float = 20.0) -> None:
        if not settings.supabase_url or not settings.supabase_publishable_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Evidence storage endpoint is not configured.",
            )
        self._base_url = settings.supabase_url.rstrip("/")
        self._publishable_key = settings.supabase_publishable_key
        self._timeout = timeout_seconds

    def _headers(self, citizen_token: str, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "apikey": self._publishable_key,
            "Authorization": f"Bearer {citizen_token}",
        }
        if extra:
            headers.update(extra)
        return headers

    def _encoded_path(self, bucket: str, object_key: str) -> str:
        clean_bucket = quote(bucket, safe="")
        clean_key = "/".join(quote(part, safe="") for part in object_key.split("/"))
        return f"{clean_bucket}/{clean_key}"

    def upload_object(
        self,
        *,
        bucket: str,
        object_key: str,
        data: bytes,
        content_type: str,
        citizen_token: str,
    ) -> None:
        url = f"{self._base_url}/storage/v1/object/{self._encoded_path(bucket, object_key)}"
        try:
            resp = httpx.post(
                url,
                headers=self._headers(
                    citizen_token,
                    {
                        "Content-Type": content_type,
                        "x-upsert": "false",
                        "Cache-Control": "no-store",
                    },
                ),
                content=data,
                timeout=self._timeout,
            )
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Evidence storage upload failed or was interrupted.",
            ) from exc

        if resp.status_code in {401, 403}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Evidence upload rejected by storage access policy.",
            )
        if resp.status_code == 409:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Conflicting object name in evidence storage.",
            )
        if resp.status_code not in {200, 201}:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Evidence storage rejected the file upload.",
            )

    def download_object(
        self,
        *,
        bucket: str,
        object_key: str,
        citizen_token: str,
    ) -> bytes:
        url = f"{self._base_url}/storage/v1/object/{self._encoded_path(bucket, object_key)}"
        try:
            resp = httpx.get(
                url,
                headers=self._headers(citizen_token),
                timeout=self._timeout,
            )
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Unable to download evidence file from storage.",
            ) from exc

        return _parse_storage_download_response(resp)

    def create_signed_url(
        self,
        *,
        bucket: str,
        object_key: str,
        expires_in_seconds: int,
        citizen_token: str,
    ) -> str:
        url = f"{self._base_url}/storage/v1/object/sign/{self._encoded_path(bucket, object_key)}"
        try:
            resp = httpx.post(
                url,
                headers=self._headers(citizen_token, {"Content-Type": "application/json"}),
                json={"expiresIn": expires_in_seconds},
                timeout=self._timeout,
            )
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Unable to reach evidence storage service.",
            ) from exc

        if resp.status_code in {401, 403}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied for evidence download link.",
            )
        if resp.status_code == 404:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Evidence file not found in storage.",
            )
        if resp.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to authorize evidence download URL.",
            )

        body = resp.json()
        raw_signed = str(body.get("signedURL") or body.get("signedUrl") or "").strip()
        if not raw_signed:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Evidence storage returned an invalid signed URL payload.",
            )
        if raw_signed.startswith("http://") or raw_signed.startswith("https://"):
            return raw_signed
        if raw_signed.startswith("/storage/v1/"):
            return f"{self._base_url}{raw_signed}"
        clean_rel = raw_signed if raw_signed.startswith("/") else f"/{raw_signed}"
        return f"{self._base_url}/storage/v1{clean_rel}"

    def delete_object(
        self,
        *,
        bucket: str,
        object_key: str,
        citizen_token: str,
    ) -> None:
        url = f"{self._base_url}/storage/v1/object/{self._encoded_path(bucket, object_key)}"
        try:
            resp = httpx.delete(
                url,
                headers=self._headers(citizen_token),
                timeout=self._timeout,
            )
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Unable to reach evidence storage during delete.",
            ) from exc

        if resp.status_code in {200, 204, 404}:
            return
        if resp.status_code in {401, 403}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Storage access policy refused attachment deletion.",
            )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to delete evidence file from storage.",
        )


def _parse_storage_download_response(resp: httpx.Response) -> bytes:
    if resp.status_code in {401, 403}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied for evidence download.",
        )
    if resp.status_code == 404:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evidence file not found in storage.",
        )
    if resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to retrieve evidence bytes from storage.",
        )
    return bytes(resp.content)


def download_storage_object_server_side(
    *,
    settings: Settings,
    bucket: str,
    object_key: str,
    timeout_seconds: float = 20.0,
) -> bytes:
    """Download private evidence bytes server-side using Supabase secret key after staff check."""
    if not settings.supabase_url or not settings.supabase_secret_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Server-side evidence download is not configured.",
        )
    clean_key = object_key.strip().lstrip("/")
    if not clean_key or ".." in clean_key.split("/"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid evidence storage object key.",
        )
    encoded_bucket = quote(bucket, safe="")
    encoded_key = "/".join(quote(part, safe="") for part in clean_key.split("/"))
    url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{encoded_bucket}/{encoded_key}"
    headers = {
        "apikey": settings.supabase_secret_key,
        "Authorization": f"Bearer {settings.supabase_secret_key}",
    }
    try:
        resp = httpx.get(url, headers=headers, timeout=timeout_seconds)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to download evidence file from storage.",
        ) from exc
    return _parse_storage_download_response(resp)


def upload_storage_object_server_side(
    *,
    settings: Settings,
    bucket: str,
    object_key: str,
    data: bytes,
    content_type: str,
    timeout_seconds: float = 20.0,
    upsert: bool = True,
) -> None:
    """Upload authorized server-generated evidence derivative using Supabase secret key."""
    if not settings.supabase_url or not settings.supabase_secret_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Server-side evidence storage upload is not configured.",
        )
    clean_key = object_key.strip().lstrip("/")
    if not clean_key or ".." in clean_key.split("/"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid evidence storage object key.",
        )
    encoded_bucket = quote(bucket, safe="")
    encoded_key = "/".join(quote(part, safe="") for part in clean_key.split("/"))
    url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{encoded_bucket}/{encoded_key}"
    headers = {
        "apikey": settings.supabase_secret_key,
        "Authorization": f"Bearer {settings.supabase_secret_key}",
        "Content-Type": content_type,
        "x-upsert": "true" if upsert else "false",
        "Cache-Control": "no-store",
    }
    try:
        resp = httpx.post(url, content=data, headers=headers, timeout=timeout_seconds)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to upload evidence derivative to storage.",
        ) from exc
    if resp.status_code in {401, 403}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Storage policy denied server-side derivative upload.",
        )
    if resp.status_code not in {200, 201}:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to persist evidence derivative to storage.",
        )


def create_signed_url_server_side(
    *,
    settings: Settings,
    bucket: str,
    object_key: str,
    expires_in_seconds: int = 60,
    timeout_seconds: float = 20.0,
) -> str:
    """Issue a short-lived signed download/playback URL strictly after Postgres ACL check."""
    if not settings.supabase_url or not settings.supabase_secret_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Server-side evidence storage signing is not configured.",
        )
    clean_key = object_key.strip().lstrip("/")
    if not clean_key or ".." in clean_key.split("/"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid evidence storage object key.",
        )
    encoded_bucket = quote(bucket, safe="")
    encoded_key = "/".join(quote(part, safe="") for part in clean_key.split("/"))
    base_url = settings.supabase_url.rstrip("/")
    url = f"{base_url}/storage/v1/object/sign/{encoded_bucket}/{encoded_key}"
    headers = {
        "apikey": settings.supabase_secret_key,
        "Authorization": f"Bearer {settings.supabase_secret_key}",
        "Content-Type": "application/json",
    }
    ttl = max(15, min(int(expires_in_seconds), 300))
    try:
        resp = httpx.post(url, json={"expiresIn": ttl}, headers=headers, timeout=timeout_seconds)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to reach evidence storage signing endpoint.",
        ) from exc
    if resp.status_code in {401, 403}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Storage access policy denied signed evidence URL.",
        )
    if resp.status_code == 404:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evidence file not found in storage.",
        )
    if resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to generate signed evidence URL.",
        )
    body = resp.json()
    raw_signed = str(body.get("signedURL") or body.get("signedUrl") or "").strip()
    if not raw_signed:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Evidence storage returned an invalid signed URL payload.",
        )
    base_url = settings.supabase_url.rstrip("/")
    if raw_signed.startswith("http://") or raw_signed.startswith("https://"):
        return raw_signed
    if raw_signed.startswith("/storage/v1/"):
        return f"{base_url}{raw_signed}"
    clean_rel = raw_signed if raw_signed.startswith("/") else f"/{raw_signed}"
    return f"{base_url}/storage/v1{clean_rel}"


def delete_storage_object_server_side(
    *,
    settings: Settings,
    bucket: str,
    object_key: str,
    timeout_seconds: float = 20.0,
) -> None:
    """Best-effort server-side rollback delete for derivative objects when DB fails."""
    if not settings.supabase_url or not settings.supabase_secret_key:
        return
    clean_key = object_key.strip().lstrip("/")
    if not clean_key or ".." in clean_key.split("/"):
        return
    encoded_bucket = quote(bucket, safe="")
    encoded_key = "/".join(quote(part, safe="") for part in clean_key.split("/"))
    url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{encoded_bucket}/{encoded_key}"
    headers = {
        "apikey": settings.supabase_secret_key,
        "Authorization": f"Bearer {settings.supabase_secret_key}",
    }
    try:
        httpx.delete(url, headers=headers, timeout=timeout_seconds)
    except httpx.HTTPError:
        return


def normalize_image_for_vision(
    raw_bytes: bytes,
    verified_mime_type: str,
    *,
    max_edge_px: int = 1280,
) -> tuple[str, str, tuple[int, int]]:
    """Decode uploaded image bytes safely, bound resolution, and return (mime, b64, dims)."""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as verified:
            verified.verify()
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail((max_edge_px, max_edge_px))
            dims = (int(img.width), int(img.height))
            buf = io.BytesIO()
            if verified_mime_type.lower().strip() == "image/png":
                if img.mode not in {"RGB", "RGBA", "L"}:
                    img = img.convert("RGB")
                img.save(buf, format="PNG", optimize=True)
                out_mime = "image/png"
            else:
                if img.mode != "RGB":
                    img = img.convert("RGB")
                img.save(buf, format="JPEG", quality=85, optimize=True)
                out_mime = "image/jpeg"
            return out_mime, base64.b64encode(buf.getvalue()).decode("ascii"), dims
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Stored evidence image appears corrupted or cannot be decoded.",
        ) from exc


def extract_pdf_text_excerpt(
    raw_bytes: bytes,
    *,
    max_pages: int = 6,
    max_chars: int = 4000,
) -> str:
    """Deterministically extract bounded text from an uploaded evidence PDF."""
    try:
        reader = PdfReader(io.BytesIO(raw_bytes), strict=False)
        chunks: list[str] = []
        for page in reader.pages[:max_pages]:
            txt = (page.extract_text() or "").strip()
            if txt:
                chunks.append(txt)
        return "\n".join(chunks).strip()[:max_chars]
    except Exception:
        return ""


def get_storage_gateway(settings: Settings) -> StorageGateway:
    """Default runtime provider constructing the citizen-JWT Supabase Storage gateway."""
    return SupabaseStorageGateway(settings)


def _has_exif_stripped_column(conn: psycopg.Connection) -> bool:
    """Detect whether DB migration 20261129000100 (exif_stripped column) is applied."""
    row = conn.execute(
        """
        SELECT EXISTS (
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = 'app'
              AND table_name = 'grievance_attachments'
              AND column_name = 'exif_stripped'
        );
        """
    ).fetchone()
    return bool(row and row[0])


def _row_to_attachment_item(row: tuple) -> GrievanceAttachmentItem:
    verified_mime = str(row[3] or row[8])
    exif_stripped = bool(row[10]) if len(row) > 10 else verified_mime.startswith("image/")
    return GrievanceAttachmentItem(
        id=row[0],
        grievance_id=row[1],
        original_filename=row[2],
        verified_mime_type=verified_mime,
        file_size_bytes=int(row[4]),
        sha256=row[5],
        scan_status=row[6],
        visibility=row[7],
        exif_stripped=exif_stripped,
        created_at=row[9],
    )


def list_grievance_evidence(
    *,
    citizen: AuthenticatedCitizen,
    grievance_id: uuid.UUID,
    settings: Settings,
) -> list[GrievanceAttachmentItem]:
    """Return active non-deleted attachments strictly for a citizen-owned grievance."""
    with open_rls_transaction(citizen.user_id, settings=settings) as conn:
        owner_row = conn.execute(
            """
            SELECT id
            FROM app.grievances
            WHERE id = %s AND citizen_user_id = %s;
            """,
            (grievance_id, citizen.user_id),
        ).fetchone()
        if owner_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Grievance not found.",
            )

        rows = conn.execute(
            """
            SELECT
                id,
                grievance_id,
                original_filename,
                verified_mime_type,
                file_size_bytes,
                sha256,
                scan_status,
                visibility,
                declared_mime_type,
                created_at
            FROM app.grievance_attachments
            WHERE grievance_id = %s AND deleted_at IS NULL
            ORDER BY created_at ASC;
            """,
            (grievance_id,),
        ).fetchall()

    return [_row_to_attachment_item(r) for r in rows]


def upload_grievance_evidence(
    *,
    citizen: AuthenticatedCitizen,
    citizen_token: str,
    grievance_id: uuid.UUID,
    raw_bytes: bytes,
    raw_filename: str | None,
    declared_mime_type: str | None,
    settings: Settings,
    gateway: StorageGateway,
) -> GrievanceAttachmentItem:
    """Validate content, strip EXIF, upload to private Storage, and record metadata safely."""
    with open_rls_transaction(citizen.user_id, settings=settings) as conn:
        owner_row = conn.execute(
            """
            SELECT id
            FROM app.grievances
            WHERE id = %s AND citizen_user_id = %s;
            """,
            (grievance_id, citizen.user_id),
        ).fetchone()
        if owner_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Grievance not found.",
            )

        active_rows = conn.execute(
            """
            SELECT sha256
            FROM app.grievance_attachments
            WHERE grievance_id = %s AND deleted_at IS NULL;
            """,
            (grievance_id,),
        ).fetchall()

    if len(active_rows) >= settings.evidence_max_files_per_grievance:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Maximum of {settings.evidence_max_files_per_grievance} evidence files "
                "allowed per grievance."
            ),
        )

    try:
        validated = validate_evidence_payload(
            raw_bytes=raw_bytes,
            raw_filename=raw_filename,
            declared_mime_type=declared_mime_type,
            user_id=citizen.user_id,
            grievance_id=grievance_id,
            allowed_mime_types=settings.evidence_allowed_mime_types,
            max_file_size_mb=settings.evidence_max_file_size_mb,
        )
    except EvidenceValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    existing_hashes = {str(r[0]) for r in active_rows}
    if validated.sha256 in existing_hashes:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Identical evidence file is already attached to this grievance.",
        )

    # Upload binaries first; never insert DB metadata if private Storage upload fails.
    gateway.upload_object(
        bucket=settings.evidence_storage_bucket,
        object_key=validated.storage_object_key,
        data=validated.sanitized_bytes,
        content_type=validated.verified_mime_type,
        citizen_token=citizen_token,
    )

    try:
        with open_rls_transaction(citizen.user_id, settings=settings) as conn:
            has_exif_col = _has_exif_stripped_column(conn)
            if has_exif_col:
                inserted = conn.execute(
                    """
                    INSERT INTO app.grievance_attachments (
                        grievance_id,
                        uploaded_by,
                        storage_bucket,
                        storage_object_key,
                        original_filename,
                        declared_mime_type,
                        verified_mime_type,
                        file_size_bytes,
                        sha256,
                        scan_status,
                        visibility,
                        exif_stripped
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        'SCAN_UNAVAILABLE', 'CASE_RESTRICTED', %s
                    )
                    RETURNING
                        id,
                        grievance_id,
                        original_filename,
                        verified_mime_type,
                        file_size_bytes,
                        sha256,
                        scan_status,
                        visibility,
                        declared_mime_type,
                        created_at,
                        exif_stripped;
                    """,
                    (
                        grievance_id,
                        citizen.user_id,
                        settings.evidence_storage_bucket,
                        validated.storage_object_key,
                        validated.original_filename,
                        validated.declared_mime_type,
                        validated.verified_mime_type,
                        validated.file_size_bytes,
                        validated.sha256,
                        validated.exif_stripped,
                    ),
                ).fetchone()
            else:
                inserted = conn.execute(
                    """
                    INSERT INTO app.grievance_attachments (
                        grievance_id,
                        uploaded_by,
                        storage_bucket,
                        storage_object_key,
                        original_filename,
                        declared_mime_type,
                        verified_mime_type,
                        file_size_bytes,
                        sha256,
                        scan_status,
                        visibility
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        'SCAN_UNAVAILABLE', 'CASE_RESTRICTED'
                    )
                    RETURNING
                        id,
                        grievance_id,
                        original_filename,
                        verified_mime_type,
                        file_size_bytes,
                        sha256,
                        scan_status,
                        visibility,
                        declared_mime_type,
                        created_at;
                    """,
                    (
                        grievance_id,
                        citizen.user_id,
                        settings.evidence_storage_bucket,
                        validated.storage_object_key,
                        validated.original_filename,
                        validated.declared_mime_type,
                        validated.verified_mime_type,
                        validated.file_size_bytes,
                        validated.sha256,
                    ),
                ).fetchone()
    except Exception as exc:
        # Compensate so orphaned private objects never remain without metadata.
        try:
            gateway.delete_object(
                bucket=settings.evidence_storage_bucket,
                object_key=validated.storage_object_key,
                citizen_token=citizen_token,
            )
        except Exception:
            pass
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to save attachment metadata safely; upload was rolled back.",
        ) from exc

    assert inserted is not None
    return _row_to_attachment_item(inserted)


async def read_bounded_upload(
    file: Any,
    *,
    max_mb: int,
) -> bytes:
    """Read an uploaded multipart file up to max_mb + 1 bytes and reject oversize files early."""
    max_bytes = max(1, max_mb) * 1024 * 1024
    raw_bytes = await file.read(max_bytes + 1)
    await file.close()
    if len(raw_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"File exceeds the maximum allowed size of {max_mb} MB.",
        )
    return raw_bytes


def create_signed_evidence_url(
    *,
    citizen: AuthenticatedCitizen,
    citizen_token: str,
    grievance_id: uuid.UUID,
    attachment_id: uuid.UUID,
    settings: Settings,
    gateway: StorageGateway,
) -> EvidenceSignedUrlResponse:
    """Issue a short-lived authorized signed URL strictly for the attachment owner."""
    with open_rls_transaction(citizen.user_id, settings=settings) as conn:
        row = conn.execute(
            """
            SELECT
                a.id,
                a.storage_bucket,
                a.storage_object_key,
                a.original_filename,
                COALESCE(a.verified_mime_type, a.declared_mime_type)
            FROM app.grievance_attachments a
            JOIN app.grievances g ON g.id = a.grievance_id
            WHERE a.id = %s
              AND a.grievance_id = %s
              AND a.deleted_at IS NULL
              AND g.citizen_user_id = %s;
            """,
            (attachment_id, grievance_id, citizen.user_id),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evidence attachment not found.",
        )

    ttl = max(15, min(int(settings.evidence_signed_url_ttl_seconds), 300))
    signed_url = gateway.create_signed_url(
        bucket=str(row[1]),
        object_key=str(row[2]),
        expires_in_seconds=ttl,
        citizen_token=citizen_token,
    )
    return EvidenceSignedUrlResponse(
        attachment_id=row[0],
        signed_url=signed_url,
        expires_in_seconds=ttl,
        filename=str(row[3]),
        verified_mime_type=str(row[4]),
    )


def delete_grievance_evidence(
    *,
    citizen: AuthenticatedCitizen,
    citizen_token: str,
    grievance_id: uuid.UUID,
    attachment_id: uuid.UUID,
    settings: Settings,
    gateway: StorageGateway,
) -> None:
    """Delete citizen-owned evidence from private Storage and soft-delete DB metadata."""
    with open_rls_transaction(citizen.user_id, settings=settings) as conn:
        row = conn.execute(
            """
            SELECT
                a.id,
                a.storage_bucket,
                a.storage_object_key
            FROM app.grievance_attachments a
            JOIN app.grievances g ON g.id = a.grievance_id
            WHERE a.id = %s
              AND a.grievance_id = %s
              AND a.uploaded_by = %s
              AND a.deleted_at IS NULL
              AND g.citizen_user_id = %s;
            """,
            (attachment_id, grievance_id, citizen.user_id, citizen.user_id),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evidence attachment not found.",
        )

    gateway.delete_object(
        bucket=str(row[1]),
        object_key=str(row[2]),
        citizen_token=citizen_token,
    )

    try:
        with open_rls_transaction(citizen.user_id, settings=settings) as conn:
            updated = conn.execute(
                """
                UPDATE app.grievance_attachments
                SET deleted_at = now()
                WHERE id = %s
                  AND grievance_id = %s
                  AND uploaded_by = %s
                  AND deleted_at IS NULL
                RETURNING id;
                """,
                (attachment_id, grievance_id, citizen.user_id),
            ).fetchone()
    except psycopg.errors.InsufficientPrivilege as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Evidence delete requires the C1 database migration to be applied by owner.",
        ) from exc

    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evidence attachment not found.",
        )
