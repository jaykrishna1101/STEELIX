"""Service layer for C2 Evidence Validation, EXIF Stripping, and Safe Derivatives."""

from __future__ import annotations

import base64
import hashlib
import io
import logging
import re
import uuid
from typing import Any

from fastapi import HTTPException, status
from PIL import Image, ImageOps, UnidentifiedImageError
from psycopg import Connection

from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.evidence_derivatives.schemas import (
    AttachmentDerivativesResponse,
    DerivativeSpec,
    EvidenceValidationResponse,
)
from app.features.officer_dashboard.schemas import StaffScopeItem
from app.services.evidence_service import (
    StorageGateway,
    delete_storage_object_server_side,
    upload_storage_object_server_side,
)

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
_ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "pdf"}
_EXT_TO_MIME = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "pdf": "application/pdf",
}
_MIME_TO_EXT = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "application/pdf": "pdf",
}

MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB limit


def sanitize_filename(filename: str) -> tuple[str, str]:
    """Validate filename against path traversal and return sanitized name + extension."""
    if not filename or not filename.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Filename must not be empty.",
        )
    trimmed = filename.strip()
    if _CONTROL_CHARS_RE.search(trimmed):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Filename contains forbidden control characters.",
        )
    if "/" in trimmed or "\\" in trimmed or ".." in trimmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Filename contains invalid path characters.",
        )
    if "." not in trimmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Filename must include an extension.",
        )
    ext = trimmed.rsplit(".", 1)[-1].lower()
    if ext not in _ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file extension '{ext}'. Allowed: JPEG, PNG, WebP, PDF.",
        )
    safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", trimmed)
    return safe_name, ext


def detect_mime(raw_bytes: bytes) -> str:
    """Inspect binary magic numbers to determine true container type."""
    if len(raw_bytes) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty or truncated.",
        )
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        return "image/webp"
    head = raw_bytes[:1024].lstrip(b"\xef\xbb\xbf\x00\t\n\r ")
    if head.startswith(b"%PDF-1.") or head.startswith(b"%PDF-2."):
        return "application/pdf"
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Unrecognized file header. Only JPEG, PNG, WebP, and PDF are allowed.",
    )


def _render_image_to_bytes(img: Image.Image, format_name: str = "WEBP", quality: int = 85) -> bytes:
    buf = io.BytesIO()
    if format_name.upper() == "WEBP":
        img.save(buf, format="WEBP", quality=quality, method=4)
    elif format_name.upper() == "JPEG":
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        img.save(buf, format="JPEG", quality=quality, optimize=True)
    else:
        img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def process_and_derive_image(
    raw_bytes: bytes,
    verified_mime: str,
) -> tuple[list[int], bool, bool, list[DerivativeSpec]]:
    """Decode, auto-orient, strip EXIF metadata, and produce safe derivatives."""
    if verified_mime == "application/pdf":
        sha = hashlib.sha256(raw_bytes).hexdigest()
        spec = DerivativeSpec(
            derivative_type="CLEAN_FULL",
            mime_type="application/pdf",
            width=1,
            height=1,
            file_size_bytes=len(raw_bytes),
            sha256=sha,
            content_base64=base64.b64encode(raw_bytes).decode("ascii"),
        )
        return [1, 1], False, False, [spec]

    try:
        with Image.open(io.BytesIO(raw_bytes)) as src:
            src.verify()

        with Image.open(io.BytesIO(raw_bytes)) as src:
            has_exif = bool(src.getexif())
            # Auto-orient based on EXIF tag 274 before stripping
            oriented = ImageOps.exif_transpose(src)
            orig_w, orig_h = oriented.size

            # Normalize color mode
            if oriented.mode not in ("RGB", "RGBA"):
                oriented = oriented.convert("RGBA" if "A" in oriented.getbands() else "RGB")

            # Clean full: metadata-free duplicate
            clean_full_img = Image.new(oriented.mode, oriented.size)
            clean_full_img.putdata(list(oriented.get_flattened_data()))
            clean_full_bytes = _render_image_to_bytes(clean_full_img, "WEBP", quality=90)
            clean_full_sha = hashlib.sha256(clean_full_bytes).hexdigest()

            # Thumbnail: max 200x200
            thumb_img = clean_full_img.copy()
            thumb_img.thumbnail((200, 200), Image.Resampling.LANCZOS)
            thumb_bytes = _render_image_to_bytes(thumb_img, "WEBP", quality=80)
            thumb_sha = hashlib.sha256(thumb_bytes).hexdigest()

            # Preview: max 800x800
            preview_img = clean_full_img.copy()
            preview_img.thumbnail((800, 800), Image.Resampling.LANCZOS)
            preview_bytes = _render_image_to_bytes(preview_img, "WEBP", quality=85)
            preview_sha = hashlib.sha256(preview_bytes).hexdigest()

    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Malformed or corrupt image binary: {exc}",
        ) from exc

    derivatives = [
        DerivativeSpec(
            derivative_type="THUMBNAIL",
            mime_type="image/webp",
            width=thumb_img.width,
            height=thumb_img.height,
            file_size_bytes=len(thumb_bytes),
            sha256=thumb_sha,
            content_base64=base64.b64encode(thumb_bytes).decode("ascii"),
        ),
        DerivativeSpec(
            derivative_type="PREVIEW",
            mime_type="image/webp",
            width=preview_img.width,
            height=preview_img.height,
            file_size_bytes=len(preview_bytes),
            sha256=preview_sha,
            content_base64=base64.b64encode(preview_bytes).decode("ascii"),
        ),
        DerivativeSpec(
            derivative_type="CLEAN_FULL",
            mime_type="image/webp",
            width=clean_full_img.width,
            height=clean_full_img.height,
            file_size_bytes=len(clean_full_bytes),
            sha256=clean_full_sha,
            content_base64=base64.b64encode(clean_full_bytes).decode("ascii"),
        ),
    ]

    return [orig_w, orig_h], True, has_exif, derivatives


def _authorize_attachment_for_derivatives(
    conn: Connection[Any],
    user_id: uuid.UUID,
    attachment_id: uuid.UUID,
) -> str:
    """Verify the actor is the owning citizen or authorized department staff for attachment_id."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                a.storage_bucket,
                g.citizen_user_id,
                g.department_id,
                g.jurisdiction_id,
                g.is_sensitive,
                g.assigned_officer_id
            FROM app.grievance_attachments a
            JOIN app.grievances g ON g.id = a.grievance_id
            WHERE a.id = %s
              AND a.deleted_at IS NULL
              AND g.deleted_at IS NULL
            LIMIT 1
            """,
            (attachment_id,),
        )
        row = cur.fetchone() if hasattr(cur, "fetchone") else None
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Evidence attachment not found or outside authorized grievance scope.",
            )

        bucket, citizen_user_id, dept_id, jur_id, is_sensitive, assigned_officer_id = row
        if str(citizen_user_id) == str(user_id):
            return str(bucket)

        cur.execute(
            """
            SELECT
                sa.id,
                sa.role,
                sa.department_id,
                d.source_department_id,
                d.department_name,
                sa.jurisdiction_id,
                j.name,
                sa.is_active
            FROM app.staff_assignments sa
            LEFT JOIN app.departments d ON d.id = sa.department_id
            LEFT JOIN app.jurisdictions j ON j.id = sa.jurisdiction_id
            WHERE sa.user_id = %s
              AND sa.is_active = true
              AND sa.role IN ('officer', 'supervisor', 'admin')
            """,
            (user_id,),
        )
        staff_rows = cur.fetchall() if hasattr(cur, "fetchall") else []

    scopes = [
        StaffScopeItem(
            assignment_id=r[0],
            role=r[1],
            department_id=r[2],
            department_code=r[3],
            department_name=r[4],
            jurisdiction_id=r[5],
            jurisdiction_name=r[6],
            is_active=bool(r[7]),
        )
        for r in staff_rows
    ]
    if not scopes:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Attachment access requires complainant ownership or active staff role.",
        )

    is_admin_global = any(s.role == "admin" and s.department_id is None for s in scopes)
    if not is_admin_global:
        in_scope = any(
            s.department_id == dept_id
            and (s.jurisdiction_id is None or s.jurisdiction_id == jur_id)
            for s in scopes
        )
        if not in_scope:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Evidence attachment is outside your department or jurisdiction scope.",
            )
        prio = {"admin": 3, "supervisor": 2, "officer": 1}
        primary_role = max(scopes, key=lambda item: prio.get(item.role, 0)).role
        if bool(is_sensitive):
            if primary_role == "officer" and str(assigned_officer_id or "") != str(user_id):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Sensitive grievance evidence requires assigned officer access.",
                )
            if primary_role == "supervisor":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Sensitive grievance evidence is restricted from supervisor access.",
                )
    return str(bucket)


def persist_derivatives_if_possible(
    conn: Connection[Any],
    attachment_id: uuid.UUID,
    derivatives: list[DerivativeSpec],
    *,
    bucket: str = "evidence_derivatives",
) -> str:
    """Persist derivative metadata to app.grievance_attachment_derivatives in this transaction.

    Derivative binaries upload separately; DB errors trigger best-effort cleanup.
    """
    with conn.cursor() as cur:
        for d in derivatives:
            if not d.storage_object_key:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Derivative binary must be stored before persisting DB metadata.",
                )
            cur.execute(
                """
                INSERT INTO app.grievance_attachment_derivatives (
                    attachment_id, derivative_type, storage_bucket,
                    storage_object_key, mime_type, width, height,
                    file_size_bytes, sha256, exif_stripped, orientation_corrected
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    attachment_id,
                    d.derivative_type,
                    bucket,
                    d.storage_object_key,
                    d.mime_type,
                    d.width,
                    d.height,
                    d.file_size_bytes,
                    d.sha256,
                    True,
                    True,
                ),
            )
    return "persisted"


_deriv_logger = logging.getLogger(__name__)


def _compensate_derivative_deletes(
    *,
    uploaded_keys: list[str],
    settings: Settings,
    bucket: str,
    actor_token: str | None,
    storage_gateway: StorageGateway | None,
) -> None:
    for obj_key in uploaded_keys:
        try:
            if storage_gateway is not None:
                storage_gateway.delete_object(
                    bucket=bucket,
                    object_key=obj_key,
                    citizen_token=actor_token or "server-authorized",
                )
            else:
                delete_storage_object_server_side(
                    settings=settings, bucket=bucket, object_key=obj_key
                )
        except Exception as cleanup_exc:
            _deriv_logger.warning(
                "Orphaned derivative object left after DB rollback: bucket=%s key=%s err=%s",
                bucket,
                obj_key,
                cleanup_exc,
            )


def validate_and_generate_derivatives(
    user_id: uuid.UUID,
    filename: str,
    declared_mime: str | None,
    content_base64: str,
    attachment_id: uuid.UUID | None,
    settings: Settings,
    *,
    actor_token: str | None = None,
    storage_gateway: StorageGateway | None = None,
) -> EvidenceValidationResponse:
    """Validate uploaded file bytes, sanitize metadata, upload binaries & persist derivatives."""
    _, ext = sanitize_filename(filename)
    try:
        raw_bytes = base64.b64decode(content_base64)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid base64 payload.",
        ) from exc

    if len(raw_bytes) > MAX_FILE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File exceeds maximum size of {MAX_FILE_BYTES // (1024 * 1024)}MB.",
        )

    verified_mime = detect_mime(raw_bytes)
    dims, exif_stripped, orientation_corrected, derivatives = process_and_derive_image(
        raw_bytes, verified_mime
    )

    storage_mode: Any = "in_memory"
    if attachment_id is not None:
        with open_rls_transaction(user_id, settings=settings) as auth_conn:
            auth_bucket = _authorize_attachment_for_derivatives(auth_conn, user_id, attachment_id)

        bucket = auth_bucket or settings.evidence_storage_bucket
        uploaded_keys: list[str] = []
        stored_derivatives: list[DerivativeSpec] = []
        try:
            for d in derivatives:
                obj_key = (
                    f"derivatives/{attachment_id}/{d.derivative_type.lower()}_{d.sha256[:12]}.webp"
                )
                raw_deriv = base64.b64decode(d.content_base64 or "")
                if storage_gateway is not None:
                    storage_gateway.upload_object(
                        bucket=bucket,
                        object_key=obj_key,
                        data=raw_deriv,
                        content_type=d.mime_type,
                        citizen_token=actor_token or "server-authorized",
                    )
                else:
                    upload_storage_object_server_side(
                        settings=settings,
                        bucket=bucket,
                        object_key=obj_key,
                        data=raw_deriv,
                        content_type=d.mime_type,
                    )
                uploaded_keys.append(obj_key)
                stored_derivatives.append(d.model_copy(update={"storage_object_key": obj_key}))

            with open_rls_transaction(user_id, settings=settings) as conn:
                storage_mode = persist_derivatives_if_possible(
                    conn, attachment_id, stored_derivatives, bucket=bucket
                )
            derivatives = stored_derivatives
        except HTTPException:
            _compensate_derivative_deletes(
                uploaded_keys=uploaded_keys,
                settings=settings,
                bucket=bucket,
                actor_token=actor_token,
                storage_gateway=storage_gateway,
            )
            raise
        except Exception as exc:
            _compensate_derivative_deletes(
                uploaded_keys=uploaded_keys,
                settings=settings,
                bucket=bucket,
                actor_token=actor_token,
                storage_gateway=storage_gateway,
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Failed to persist attachment derivative metadata.",
            ) from exc

    return EvidenceValidationResponse(
        is_valid=True,
        verified_mime_type=verified_mime,
        canonical_extension=_MIME_TO_EXT.get(verified_mime, ext),
        original_size_bytes=len(raw_bytes),
        original_dimensions=dims,
        exif_stripped=exif_stripped,
        orientation_corrected=orientation_corrected,
        derivatives=derivatives,
        storage_mode=storage_mode,
    )


def list_attachment_derivatives(
    user_id: uuid.UUID,
    attachment_id: uuid.UUID,
    settings: Settings,
) -> AttachmentDerivativesResponse:
    """Fetch derivatives for an authorized attachment (owner citizen or scoped staff)."""
    with open_rls_transaction(user_id, settings=settings) as conn:
        _authorize_attachment_for_derivatives(conn, user_id, attachment_id)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT derivative_type, mime_type, width, height,
                       file_size_bytes, sha256, storage_object_key
                FROM app.grievance_attachment_derivatives
                WHERE attachment_id = %s
                ORDER BY width ASC
                """,
                (attachment_id,),
            )
            rows = cur.fetchall()
            derivatives = [
                DerivativeSpec(
                    derivative_type=r[0],
                    mime_type=r[1],
                    width=r[2],
                    height=r[3],
                    file_size_bytes=r[4],
                    sha256=r[5],
                    storage_object_key=r[6],
                )
                for r in rows
            ]
            return AttachmentDerivativesResponse(
                attachment_id=attachment_id,
                derivatives=derivatives,
                storage_mode="persisted",
            )
