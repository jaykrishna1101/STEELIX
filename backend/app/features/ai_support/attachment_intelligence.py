"""Dedicated Attachment Analysis Sub-Agent for LokSuno Citizen Support AI.

Handles citizen-uploaded PDFs (e.g. grievance acknowledgement receipts) and single/multiple
evidence images using Pillow verification/normalization, deterministic pypdf text extraction,
tracking-reference parsing, and a dedicated multimodal vision extraction pass.
"""

from __future__ import annotations

import base64
import io
import logging
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError
from pypdf import PdfReader

from app.features.ai_support.errors import SupportRuntimeError
from app.features.ai_support.provider import PromptImageInput, SupportLLMProvider, SupportLLMRequest
from app.features.ai_support.schemas import SessionAttachmentSummary, SupportedLocale

logger = logging.getLogger(__name__)

MAX_ATTACHMENT_FILES_PER_TURN = 5
MAX_ATTACHMENT_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB matching frontend evidence-utils.ts
MAX_IMAGE_EDGE_PX = 1280
MAX_PDF_PAGES = 6

ALLOWED_IMAGE_MIMES = frozenset({"image/jpeg", "image/png", "image/webp"})
ALLOWED_PDF_MIMES = frozenset({"application/pdf"})
ALLOWED_ATTACHMENT_MIMES = ALLOWED_IMAGE_MIMES | ALLOWED_PDF_MIMES

_EXT_TO_MIME: dict[str, str] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}

_TRACKING_REF_RE = re.compile(r"\bLS-\d{4}-[A-Z0-9]{3,16}\b")
_RECEIPT_KEYWORDS = (
    "loksuno",
    "lok suno",
    "tracking reference",
    "acknowledgement receipt",
    "grievance acknowledgement",
    "submitted at",
    "taluka & locality",
)


@dataclass(frozen=True)
class RawAttachmentUpload:
    """Raw file bytes received from multipart upload before inspection."""

    filename: str
    content_type: str | None
    data: bytes


@dataclass(frozen=True)
class AttachmentBatchAnalysis:
    """Combined structured output produced by AttachmentAnalysisSubAgent."""

    attachments: list[SessionAttachmentSummary] = field(default_factory=list)
    prompt_images: list[PromptImageInput] = field(default_factory=list)
    extracted_tracking_refs: list[str] = field(default_factory=list)
    combined_visual_summary: str = ""
    combined_document_summary: str = ""
    recommended_purpose: str = "unknown"
    attachable_filenames: list[str] = field(default_factory=list)
    rejected_filenames: list[dict[str, str]] = field(default_factory=list)


def _normalize_filename(filename: str | None, index: int) -> str:
    clean = Path((filename or "").strip()).name
    if not clean:
        return f"attachment_{index + 1}"
    return clean[:180]


def _resolve_mime_type(filename: str, content_type: str | None) -> str | None:
    raw_ct = (content_type or "").split(";", 1)[0].strip().lower()
    if raw_ct == "image/jpg":
        raw_ct = "image/jpeg"
    if raw_ct in ALLOWED_ATTACHMENT_MIMES:
        return raw_ct
    ext = Path(filename).suffix.lower()
    inferred = _EXT_TO_MIME.get(ext)
    if inferred and (not raw_ct or raw_ct in {"application/octet-stream", "binary/octet-stream"}):
        return inferred
    return None


def _dedupe_tracking_refs(*texts: str) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for chunk in texts:
        if not chunk:
            continue
        for match in _TRACKING_REF_RE.findall(chunk.upper()):
            if match not in seen:
                seen.add(match)
                ordered.append(match)
    return ordered


def _looks_like_receipt(text: str, tracking_refs: list[str]) -> bool:
    if tracking_refs:
        return True
    lowered = text.lower()
    return sum(1 for kw in _RECEIPT_KEYWORDS if kw in lowered) >= 2


def _inspect_pdf_bytes(
    *,
    attachment_id: str,
    filename: str,
    mime_type: str,
    data: bytes,
) -> SessionAttachmentSummary:
    if not data.lstrip().startswith(b"%PDF"):
        return SessionAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            mime_type=mime_type,
            size_bytes=len(data),
            file_kind="pdf",
            analysis_status="failed",
            attachment_purpose="unknown",
            attachable_to_form=False,
            error_reason="File header does not match a valid PDF document.",
        )
    try:
        reader = PdfReader(io.BytesIO(data))
        if getattr(reader, "is_encrypted", False):
            return SessionAttachmentSummary(
                attachment_id=attachment_id,
                filename=filename,
                mime_type=mime_type,
                size_bytes=len(data),
                file_kind="pdf",
                analysis_status="failed",
                attachment_purpose="unknown",
                attachable_to_form=False,
                error_reason="Password-protected PDF cannot be read automatically.",
            )
        pages_text: list[str] = []
        for page in reader.pages[:MAX_PDF_PAGES]:
            text = (page.extract_text() or "").strip()
            if text:
                pages_text.append(text)
    except Exception as exc:
        logger.warning("Failed to parse PDF attachment %s: %s", filename, exc)
        return SessionAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            mime_type=mime_type,
            size_bytes=len(data),
            file_kind="pdf",
            analysis_status="failed",
            attachment_purpose="unknown",
            attachable_to_form=False,
            error_reason="Could not read text from this PDF file (corrupt or unsupported PDF).",
        )

    full_text = re.sub(r"\s+", " ", "\n".join(pages_text)).strip()
    refs = _dedupe_tracking_refs(full_text)
    is_receipt = _looks_like_receipt(full_text, refs)
    if not full_text:
        return SessionAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            mime_type=mime_type,
            size_bytes=len(data),
            file_kind="pdf",
            analysis_status="partial",
            attachment_purpose="complaint_evidence",
            attachable_to_form=True,
            extracted_tracking_refs=[],
            summary_text=(
                "Valid PDF uploaded, but no selectable text was found "
                "(it may be a scanned document)."
            ),
            extracted_text_excerpt="",
        )

    purpose = "receipt_status" if is_receipt else "complaint_evidence"
    summary_parts: list[str] = []
    if refs:
        summary_parts.append(f"Detected LokSuno tracking reference(s): {', '.join(refs)}.")
    summary_parts.append(
        "Extracted PDF text excerpt: " + full_text[:450] + ("..." if len(full_text) > 450 else "")
    )
    return SessionAttachmentSummary(
        attachment_id=attachment_id,
        filename=filename,
        mime_type=mime_type,
        size_bytes=len(data),
        file_kind="pdf",
        analysis_status="analyzed",
        attachment_purpose=purpose,
        attachable_to_form=not is_receipt,
        extracted_tracking_refs=refs,
        summary_text=" ".join(summary_parts)[:1200],
        extracted_text_excerpt=full_text[:2000],
    )


def _normalize_image_bytes(data: bytes, target_mime: str) -> tuple[str, str, tuple[int, int]]:
    """Verify image integrity via Pillow, normalize orientation/size, and return base64."""
    with Image.open(io.BytesIO(data)) as verified:
        verified.verify()

    with Image.open(io.BytesIO(data)) as img:
        img = ImageOps.exif_transpose(img)
        img.thumbnail((MAX_IMAGE_EDGE_PX, MAX_IMAGE_EDGE_PX))
        dims = (int(img.width), int(img.height))
        buf = io.BytesIO()
        if target_mime == "image/png":
            if img.mode not in {"RGB", "RGBA", "L"}:
                img = img.convert("RGB")
            img.save(buf, format="PNG", optimize=True)
            out_mime = "image/png"
        else:
            if img.mode != "RGB":
                img = img.convert("RGB")
            img.save(buf, format="JPEG", quality=85, optimize=True)
            out_mime = "image/jpeg"
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return out_mime, b64, dims


_VISION_SYSTEM_PROMPT = """You are the Attachment Visual Inspector sub-agent in LokSuno.
Inspect all uploaded citizen images accurately and objectively. Do not invent facts.

Return STRICT JSON matching this schema:
{
  "attachment_purpose": "receipt_status" | "complaint_evidence" | "document",
  "visual_summary": "concise factual description of visible problem, severity, and signage",
  "extracted_tracking_refs": ["LS-YYYY-... references if visible in screenshots or receipts"],
  "detected_text": ["legible signs, road names, meter/pole numbers, receipt lines"],
  "suspected_category": "best civic category or empty string if unclear",
  "suspected_severity": "low | medium | high | critical",
  "per_file_notes": [
    {"filename": "exact filename", "summary": "what this specific image shows"}
  ]
}"""


class AttachmentAnalysisSubAgent:
    """Coordinates PDF parsing + multimodal vision extraction over citizen uploads."""

    def __init__(self, provider: SupportLLMProvider) -> None:
        self._provider = provider

    async def analyze_uploads(
        self,
        *,
        uploads: list[RawAttachmentUpload],
        citizen_note: str,
        preferred_language: SupportedLocale,
        trace_id: str,
    ) -> AttachmentBatchAnalysis:
        """Validate, extract, and visually inspect up to 5 citizen-uploaded files."""
        summaries: list[SessionAttachmentSummary] = []
        prompt_images: list[PromptImageInput] = []
        image_indices: list[int] = []
        rejected: list[dict[str, str]] = []

        for idx, upload in enumerate(uploads):
            filename = _normalize_filename(upload.filename, idx)
            attachment_id = f"att_{uuid.uuid4().hex[:10]}"
            if idx >= MAX_ATTACHMENT_FILES_PER_TURN:
                reason = f"Exceeds the {MAX_ATTACHMENT_FILES_PER_TURN}-file limit per submission."
                summaries.append(
                    SessionAttachmentSummary(
                        attachment_id=attachment_id,
                        filename=filename,
                        mime_type=(upload.content_type or "application/octet-stream")[:64],
                        size_bytes=len(upload.data),
                        file_kind="image",
                        analysis_status="rejected",
                        attachment_purpose="unknown",
                        attachable_to_form=False,
                        error_reason=reason,
                    )
                )
                rejected.append({"filename": filename, "reason": reason})
                continue

            if not upload.data:
                reason = "Uploaded file is empty (0 bytes)."
                summaries.append(
                    SessionAttachmentSummary(
                        attachment_id=attachment_id,
                        filename=filename,
                        mime_type=(upload.content_type or "application/octet-stream")[:64],
                        size_bytes=0,
                        file_kind="image",
                        analysis_status="rejected",
                        attachment_purpose="unknown",
                        attachable_to_form=False,
                        error_reason=reason,
                    )
                )
                rejected.append({"filename": filename, "reason": reason})
                continue

            if len(upload.data) > MAX_ATTACHMENT_SIZE_BYTES:
                reason = "File exceeds the 10 MB size limit."
                summaries.append(
                    SessionAttachmentSummary(
                        attachment_id=attachment_id,
                        filename=filename,
                        mime_type=(upload.content_type or "application/octet-stream")[:64],
                        size_bytes=len(upload.data),
                        file_kind="image",
                        analysis_status="rejected",
                        attachment_purpose="unknown",
                        attachable_to_form=False,
                        error_reason=reason,
                    )
                )
                rejected.append({"filename": filename, "reason": reason})
                continue

            resolved_mime = _resolve_mime_type(filename, upload.content_type)
            if resolved_mime is None:
                reason = "Unsupported file type. Allowed formats: JPG, PNG, WEBP, and PDF."
                summaries.append(
                    SessionAttachmentSummary(
                        attachment_id=attachment_id,
                        filename=filename,
                        mime_type=(upload.content_type or "application/octet-stream")[:64],
                        size_bytes=len(upload.data),
                        file_kind="image",
                        analysis_status="rejected",
                        attachment_purpose="unknown",
                        attachable_to_form=False,
                        error_reason=reason,
                    )
                )
                rejected.append({"filename": filename, "reason": reason})
                continue

            if resolved_mime in ALLOWED_PDF_MIMES:
                pdf_summary = _inspect_pdf_bytes(
                    attachment_id=attachment_id,
                    filename=filename,
                    mime_type=resolved_mime,
                    data=upload.data,
                )
                summaries.append(pdf_summary)
                if not pdf_summary.attachable_to_form and pdf_summary.error_reason:
                    rejected.append({"filename": filename, "reason": pdf_summary.error_reason})
                continue

            try:
                norm_mime, b64, dims = _normalize_image_bytes(upload.data, resolved_mime)
            except (UnidentifiedImageError, OSError, ValueError) as exc:
                logger.warning("Corrupt/invalid image %s: %s", filename, exc)
                reason = "Image file appears corrupted or cannot be decoded."
                summaries.append(
                    SessionAttachmentSummary(
                        attachment_id=attachment_id,
                        filename=filename,
                        mime_type=resolved_mime,
                        size_bytes=len(upload.data),
                        file_kind="image",
                        analysis_status="failed",
                        attachment_purpose="unknown",
                        attachable_to_form=False,
                        error_reason=reason,
                    )
                )
                rejected.append({"filename": filename, "reason": reason})
                continue

            prompt_images.append(
                PromptImageInput(filename=filename, mime_type=norm_mime, base64_data=b64)
            )
            image_indices.append(len(summaries))
            summaries.append(
                SessionAttachmentSummary(
                    attachment_id=attachment_id,
                    filename=filename,
                    mime_type=resolved_mime,
                    size_bytes=len(upload.data),
                    file_kind="image",
                    analysis_status="analyzed",
                    attachment_purpose="complaint_evidence",
                    attachable_to_form=True,
                    summary_text=(
                        f"Image ({dims[0]}x{dims[1]} px) validated and staged for grievance "
                        "attachment. Visual analysis is deferred to server-side officer / "
                        "department AI review after submission."
                    ),
                )
            )

        all_refs = _dedupe_tracking_refs(
            *(s.extracted_text_excerpt for s in summaries),
            *(ref for s in summaries for ref in s.extracted_tracking_refs),
        )
        doc_notes = [s.summary_text for s in summaries if s.file_kind == "pdf" and s.summary_text]
        recommended_purpose = self._resolve_batch_purpose(summaries, all_refs, "")
        attachable_filenames = [s.filename for s in summaries if s.attachable_to_form]

        # Intentionally return prompt_images=[] and skip _run_vision_pass on citizen chat turns
        # so multimodal LLM credits are reserved for server-side officer / department AI review.
        _ = (citizen_note, preferred_language, trace_id, prompt_images, image_indices)

        return AttachmentBatchAnalysis(
            attachments=summaries,
            prompt_images=[],
            extracted_tracking_refs=all_refs,
            combined_visual_summary="",
            combined_document_summary="\n".join(doc_notes),
            recommended_purpose=recommended_purpose,
            attachable_filenames=attachable_filenames,
            rejected_filenames=rejected,
        )

    async def _run_vision_pass(
        self,
        *,
        summaries: list[SessionAttachmentSummary],
        image_indices: list[int],
        prompt_images: list[PromptImageInput],
        citizen_note: str,
        preferred_language: SupportedLocale,
        trace_id: str,
    ) -> tuple[str, list[str], str]:
        file_list = ", ".join(img.filename for img in prompt_images)
        user_prompt = (
            f"Citizen note: {citizen_note or '(Citizen uploaded files without extra text)'}\n"
            f"Attached images ({len(prompt_images)}): {file_list}\n"
            "Inspect every image carefully and return JSON."
        )
        vision_req = SupportLLMRequest(
            system_prompt=_VISION_SYSTEM_PROMPT,
            user_message=user_prompt,
            context_messages=[],
            preferred_language=preferred_language,
            trace_id=trace_id,
            images=prompt_images,
        )
        raw_json_fn = getattr(self._provider, "generate_raw_json", None)
        if not callable(raw_json_fn):
            return self._mark_vision_unavailable(summaries, image_indices)

        try:
            result: dict[str, Any] = await raw_json_fn(vision_req)
        except (SupportRuntimeError, Exception) as exc:
            logger.warning("Attachment vision inspection failed cleanly (%s): %s", trace_id, exc)
            return self._mark_vision_unavailable(summaries, image_indices)

        visual_summary = str(result.get("visual_summary") or "").strip()
        detected_text = result.get("detected_text") or []
        detected_str = (
            " | ".join(str(item).strip() for item in detected_text if str(item).strip())
            if isinstance(detected_text, list)
            else str(detected_text or "")
        )
        vision_refs_raw = result.get("extracted_tracking_refs") or []
        vision_refs = _dedupe_tracking_refs(
            visual_summary,
            detected_str,
            *(str(item) for item in vision_refs_raw if isinstance(vision_refs_raw, list)),
        )
        purpose_raw = str(result.get("attachment_purpose") or "complaint_evidence").strip().lower()
        if purpose_raw not in {"receipt_status", "complaint_evidence", "document"}:
            purpose_raw = "complaint_evidence"
        if vision_refs and purpose_raw == "document":
            purpose_raw = "receipt_status"

        suspected_category = str(result.get("suspected_category") or "").strip()[:120] or None
        suspected_severity = str(result.get("suspected_severity") or "").strip()[:40] or None

        per_file_map: dict[str, str] = {}
        for item in result.get("per_file_notes") or []:
            if isinstance(item, dict) and item.get("filename"):
                per_file_map[str(item["filename"]).strip()] = str(item.get("summary") or "").strip()

        for idx in image_indices:
            existing = summaries[idx]
            note = per_file_map.get(existing.filename) or visual_summary or existing.summary_text
            if detected_str and detected_str not in note:
                note = f"{note} Visible text: {detected_str}"
            next_status = "analyzed" if (visual_summary or per_file_map) else "partial"
            next_purpose = (
                "receipt_status" if purpose_raw == "receipt_status" else "complaint_evidence"
            )
            summaries[idx] = existing.model_copy(
                update={
                    "analysis_status": next_status,
                    "attachment_purpose": next_purpose,
                    "attachable_to_form": purpose_raw != "receipt_status",
                    "extracted_tracking_refs": vision_refs,
                    "summary_text": note[:1200],
                    "extracted_text_excerpt": detected_str[:2000],
                    "suspected_category": suspected_category,
                    "suspected_severity": suspected_severity,
                }
            )
        return visual_summary[:1200], vision_refs, purpose_raw

    @staticmethod
    def _mark_vision_unavailable(
        summaries: list[SessionAttachmentSummary],
        image_indices: list[int],
    ) -> tuple[str, list[str], str]:
        for idx in image_indices:
            existing = summaries[idx]
            summaries[idx] = existing.model_copy(
                update={
                    "analysis_status": "partial",
                    "attachable_to_form": True,
                    "error_reason": (
                        "Automatic visual inspection was unavailable, though this image is still "
                        "ready to attach as grievance evidence."
                    ),
                }
            )
        return "", [], "complaint_evidence"

    @staticmethod
    def _resolve_batch_purpose(
        summaries: list[SessionAttachmentSummary],
        all_refs: list[str],
        vision_purpose: str,
    ) -> str:
        purposes = {s.attachment_purpose for s in summaries if s.attachment_purpose != "unknown"}
        if "receipt_status" in purposes or (all_refs and "complaint_evidence" not in purposes):
            return "receipt_status"
        if vision_purpose == "receipt_status":
            return "receipt_status"
        if "complaint_evidence" in purposes:
            return "complaint_evidence"
        return "document" if purposes else "unknown"
