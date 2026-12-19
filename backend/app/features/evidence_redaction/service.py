"""Service logic for P5 Evidence Redaction Workflow and Audit."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from PIL import Image, ImageDraw, ImageFilter, ImageOps, UnidentifiedImageError
from psycopg import Connection

from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.evidence_redaction.schemas import (
    AttachmentRedactionHistoryResponse,
    BoundingBox,
    EvidencePreviewResponse,
    EvidenceRedactionRequest,
    EvidenceRedactionResponse,
    RedactionEventRecord,
)
from app.features.officer_dashboard.service import (
    pick_primary_role,
    resolve_staff_scopes,
)
from app.services.evidence_service import (
    StorageGateway,
    delete_storage_object_server_side,
    download_storage_object_server_side,
    upload_storage_object_server_side,
)


@dataclass(frozen=True)
class AuthorizedRedactionAttachment:
    attachment_id: uuid.UUID
    grievance_id: uuid.UUID
    storage_bucket: str
    storage_object_key: str
    source_sha256: str
    mime_type: str


def _authorize_staff_attachment_in_conn(
    conn: Connection[Any],
    user_id: uuid.UUID,
    attachment_id: uuid.UUID,
) -> AuthorizedRedactionAttachment:
    """Enforce active staff role + grievance scope & sensitive boundaries under RLS."""
    scopes = resolve_staff_scopes(conn, user_id)
    primary_role = pick_primary_role(scopes)
    is_admin_global = any(s.role == "admin" and s.department_id is None for s in scopes)

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                a.id,
                a.grievance_id,
                a.storage_bucket,
                a.storage_object_key,
                a.sha256,
                COALESCE(a.verified_mime_type, a.declared_mime_type, 'application/octet-stream'),
                a.visibility,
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

    (
        att_id,
        g_id,
        bucket,
        object_key,
        sha256_val,
        mime_type,
        visibility,
        dept_id,
        jur_id,
        is_sensitive,
        assigned_officer_id,
    ) = row

    if str(visibility or "") == "PRIVATE_REDACTED":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Redacted derivative attachments cannot be re-redacted.",
        )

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
        if bool(is_sensitive):
            if primary_role == "officer" and str(assigned_officer_id or "") != str(user_id):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Sensitive evidence requires assigned officer or admin authority.",
                )
            if primary_role == "supervisor":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Sensitive grievance evidence is restricted from supervisor access.",
                )

    if not object_key or not sha256_val:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Stored evidence metadata is incomplete and cannot be safely redacted.",
        )

    return AuthorizedRedactionAttachment(
        attachment_id=att_id if isinstance(att_id, uuid.UUID) else uuid.UUID(str(att_id)),
        grievance_id=g_id if isinstance(g_id, uuid.UUID) else uuid.UUID(str(g_id)),
        storage_bucket=str(bucket),
        storage_object_key=str(object_key),
        source_sha256=str(sha256_val),
        mime_type=str(mime_type),
    )


def apply_redaction_to_image(
    raw_bytes: bytes,
    boxes: list[BoundingBox],
    style: str,
) -> tuple[bytes, str, int]:
    """Validate bounding boxes strictly against image size and render clean WebP output."""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as probe:
            probe.verify()

        with Image.open(io.BytesIO(raw_bytes)) as src:
            oriented = ImageOps.exif_transpose(src)
            mode = "RGBA" if "A" in oriented.getbands() else "RGB"
            img = oriented.convert(mode)
            draw = ImageDraw.Draw(img)
            img_w, img_h = img.size

            for b in boxes:
                if (
                    b.x >= img_w
                    or b.y >= img_h
                    or (b.x + b.width) > img_w
                    or (b.y + b.height) > img_h
                ):
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail=(
                            f"Redaction box ({b.x},{b.y},{b.width},{b.height}) exceeds "
                            f"image dimensions ({img_w}x{img_h})."
                        ),
                    )

            boxes_applied = 0
            for b in boxes:
                x0, y0 = b.x, b.y
                x1, y1 = b.x + b.width, b.y + b.height

                if style == "SOLID_BLACK":
                    fill_color = (0, 0, 0, 255) if mode == "RGBA" else (0, 0, 0)
                    draw.rectangle([x0, y0, x1, y1], fill=fill_color)
                elif style == "BLUR":
                    region = img.crop((x0, y0, x1, y1))
                    blurred = region.filter(ImageFilter.GaussianBlur(radius=16))
                    img.paste(blurred, (x0, y0))
                else:  # PIXELATE
                    region = img.crop((x0, y0, x1, y1))
                    rw, rh = x1 - x0, y1 - y0
                    small = region.resize(
                        (max(1, rw // 10), max(1, rh // 10)),
                        resample=Image.Resampling.NEAREST,
                    )
                    pixelated = small.resize((rw, rh), resample=Image.Resampling.NEAREST)
                    img.paste(pixelated, (x0, y0))

                boxes_applied += 1

            if boxes_applied == 0:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="At least one valid redaction bounding box is required.",
                )

            clean = Image.new(mode, img.size)
            clean.putdata(list(img.get_flattened_data()))

            buf = io.BytesIO()
            clean.save(buf, format="WEBP", quality=90, method=4)
            redacted_bytes = buf.getvalue()
            sha = hashlib.sha256(redacted_bytes).hexdigest()

            return redacted_bytes, sha, boxes_applied

    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Malformed image binary could not be processed: {exc}",
        ) from exc


def persist_redaction_event(
    conn: Connection[Any],
    redaction_id: uuid.UUID,
    attachment_id: uuid.UUID,
    user_id: uuid.UUID,
    reason: str,
    style: str,
    boxes: list[BoundingBox],
    sha256: str,
    *,
    object_key: str | None = None,
    source_sha256: str | None = None,
    grievance_id: uuid.UUID | None = None,
) -> str:
    """Persist redaction, disclosure, and timeline records in this Postgres transaction.

    Storage upload runs separately beforehand; DB errors trigger best-effort cleanup.
    """
    boxes_data = [b.model_dump() for b in boxes]
    resolved_key = object_key or f"redacted/{attachment_id}/{redaction_id}.webp"
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO app.evidence_redaction_events (
                id, attachment_id, redacted_by_user_id, reason,
                redaction_style, bounding_boxes, redacted_storage_object_key,
                redacted_sha256, source_sha256
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                redaction_id,
                attachment_id,
                user_id,
                reason,
                style,
                json.dumps(boxes_data),
                resolved_key,
                sha256,
                source_sha256,
            ),
        )
        if grievance_id is not None:
            cur.execute(
                """
                INSERT INTO app.data_disclosure_audit_logs (
                    grievance_id, requested_by_user_id, audience,
                    fields_redacted, anonymisation_rule_applied
                ) VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    grievance_id,
                    user_id,
                    "OFFICER_EXTERNAL",
                    ["evidence_attachment_region"],
                    f"p5_visual_redaction:{style}",
                ),
            )
            cur.execute(
                """
                SELECT app.append_audit_event(
                    %s::uuid, 'staff', 'evidence.redacted',
                    'app.evidence_redaction_events', %s, 'p5-evidence-redaction-v1',
                    'SUCCEEDED', %s::jsonb
                )
                """,
                (
                    str(grievance_id),
                    str(redaction_id),
                    json.dumps(
                        {
                            "attachment_id": str(attachment_id),
                            "redaction_style": style,
                            "boxes_applied": len(boxes),
                            "redacted_sha256": sha256,
                        }
                    ),
                ),
            )
    return "persisted"


def _download_authoritative_bytes(
    *,
    auth_att: AuthorizedRedactionAttachment,
    settings: Settings,
    actor_token: str | None,
    storage_gateway: StorageGateway | None,
) -> bytes:
    if storage_gateway is not None:
        raw_bytes = storage_gateway.download_object(
            bucket=auth_att.storage_bucket or settings.evidence_storage_bucket,
            object_key=auth_att.storage_object_key,
            citizen_token=actor_token or "server-authorized",
        )
    else:
        raw_bytes = download_storage_object_server_side(
            settings=settings,
            bucket=auth_att.storage_bucket or settings.evidence_storage_bucket,
            object_key=auth_att.storage_object_key,
        )

    downloaded_sha = hashlib.sha256(raw_bytes).hexdigest()
    if downloaded_sha != auth_att.source_sha256:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Stored attachment checksum mismatch; evidence integrity check failed.",
        )
    return raw_bytes


def get_staff_attachment_preview(
    user_id: uuid.UUID,
    attachment_id: uuid.UUID,
    settings: Settings,
    *,
    actor_token: str | None = None,
    storage_gateway: StorageGateway | None = None,
) -> EvidencePreviewResponse:
    """Return authorized oriented image preview and pixel dimensions for visual redaction."""
    with open_rls_transaction(user_id, settings=settings) as conn:
        auth_att = _authorize_staff_attachment_in_conn(conn, user_id, attachment_id)

    raw_bytes = _download_authoritative_bytes(
        auth_att=auth_att,
        settings=settings,
        actor_token=actor_token,
        storage_gateway=storage_gateway,
    )
    try:
        with Image.open(io.BytesIO(raw_bytes)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(raw_bytes)) as src:
            oriented = ImageOps.exif_transpose(src)
            mode = "RGBA" if "A" in oriented.getbands() else "RGB"
            preview_img = oriented.convert(mode)
            buf = io.BytesIO()
            preview_img.save(buf, format="PNG", optimize=True)
            img_w, img_h = preview_img.size
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Stored attachment is not a decodable raster image for redaction.",
        ) from exc

    return EvidencePreviewResponse(
        attachment_id=auth_att.attachment_id,
        grievance_id=auth_att.grievance_id,
        mime_type="image/png",
        width=img_w,
        height=img_h,
        sha256=auth_att.source_sha256,
        image_base64=base64.b64encode(buf.getvalue()).decode("ascii"),
    )


_redaction_logger = logging.getLogger(__name__)


def _compensate_storage_delete(
    *,
    settings: Settings,
    bucket: str,
    object_key: str,
    actor_token: str | None,
    storage_gateway: StorageGateway | None,
) -> None:
    try:
        if storage_gateway is not None:
            storage_gateway.delete_object(
                bucket=bucket,
                object_key=object_key,
                citizen_token=actor_token or "server-authorized",
            )
        else:
            delete_storage_object_server_side(
                settings=settings,
                bucket=bucket,
                object_key=object_key,
            )
    except Exception as cleanup_exc:
        _redaction_logger.warning(
            "Orphaned redacted object left after DB rollback failure: bucket=%s key=%s err=%s",
            bucket,
            object_key,
            cleanup_exc,
        )


def process_redaction(
    user_id: uuid.UUID,
    payload: EvidenceRedactionRequest,
    settings: Settings,
    *,
    actor_token: str | None = None,
    storage_gateway: StorageGateway | None = None,
) -> EvidenceRedactionResponse:
    """Execute visual redaction bound to an authorized stored attachment and log audit trail."""
    with open_rls_transaction(user_id, settings=settings) as conn:
        auth_att = _authorize_staff_attachment_in_conn(conn, user_id, payload.attachment_id)

    raw_bytes = _download_authoritative_bytes(
        auth_att=auth_att,
        settings=settings,
        actor_token=actor_token,
        storage_gateway=storage_gateway,
    )

    if payload.image_base64:
        try:
            supplied_bytes = base64.b64decode(payload.image_base64)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid base64 payload.",
            ) from exc
        if hashlib.sha256(supplied_bytes).hexdigest() != auth_att.source_sha256:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Supplied image bytes do not match authoritative attachment digest.",
            )

    redacted_bytes, sha256, applied = apply_redaction_to_image(
        raw_bytes, payload.bounding_boxes, payload.redaction_style
    )

    redaction_id = uuid.uuid4()
    redacted_key = f"redacted/{payload.attachment_id}/{redaction_id}.webp"
    upload_bucket = auth_att.storage_bucket or settings.evidence_storage_bucket

    if storage_gateway is not None:
        storage_gateway.upload_object(
            bucket=upload_bucket,
            object_key=redacted_key,
            data=redacted_bytes,
            content_type="image/webp",
            citizen_token=actor_token or "server-authorized",
        )
    else:
        upload_storage_object_server_side(
            settings=settings,
            bucket=upload_bucket,
            object_key=redacted_key,
            data=redacted_bytes,
            content_type="image/webp",
        )

    try:
        with open_rls_transaction(user_id, settings=settings) as conn:
            persist_redaction_event(
                conn=conn,
                redaction_id=redaction_id,
                attachment_id=payload.attachment_id,
                user_id=user_id,
                reason=payload.reason,
                style=payload.redaction_style,
                boxes=payload.bounding_boxes,
                sha256=sha256,
                object_key=redacted_key,
                source_sha256=auth_att.source_sha256,
                grievance_id=auth_att.grievance_id,
            )
    except HTTPException:
        _compensate_storage_delete(
            settings=settings,
            bucket=upload_bucket,
            object_key=redacted_key,
            actor_token=actor_token,
            storage_gateway=storage_gateway,
        )
        raise
    except Exception as exc:
        _compensate_storage_delete(
            settings=settings,
            bucket=upload_bucket,
            object_key=redacted_key,
            actor_token=actor_token,
            storage_gateway=storage_gateway,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to persist redaction and disclosure audit records.",
        ) from exc

    return EvidenceRedactionResponse(
        redaction_id=redaction_id,
        attachment_id=payload.attachment_id,
        redacted_image_base64=base64.b64encode(redacted_bytes).decode("ascii"),
        boxes_applied=applied,
        redacted_sha256=sha256,
        source_sha256=auth_att.source_sha256,
        redacted_storage_object_key=redacted_key,
        storage_mode="persisted",
    )


def get_attachment_redactions(
    user_id: uuid.UUID,
    attachment_id: uuid.UUID,
    settings: Settings,
) -> AttachmentRedactionHistoryResponse:
    """Fetch redaction history for an authorized staff-accessible attachment."""
    with open_rls_transaction(user_id, settings=settings) as conn:
        _authorize_staff_attachment_in_conn(conn, user_id, attachment_id)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, attachment_id, redacted_by_user_id, reason,
                       redaction_style, jsonb_array_length(bounding_boxes),
                       source_sha256, created_at
                FROM app.evidence_redaction_events
                WHERE attachment_id = %s
                ORDER BY created_at DESC
                """,
                (attachment_id,),
            )
            rows = cur.fetchall()
            events = [
                RedactionEventRecord(
                    id=r[0],
                    attachment_id=r[1],
                    redacted_by_user_id=r[2],
                    reason=r[3],
                    redaction_style=r[4],
                    boxes_count=r[5] or 0,
                    source_sha256=r[6],
                    created_at=r[7] or datetime.now(UTC),
                )
                for r in rows
            ]
            return AttachmentRedactionHistoryResponse(
                attachment_id=attachment_id,
                events=events,
                storage_mode="persisted",
            )
