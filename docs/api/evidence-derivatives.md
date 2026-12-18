# C2 — Evidence Validation & Safe Derivatives API Contract

## Purpose
Enforces server-side binary validation, orientation normalization, EXIF/GPS stripping, and deterministic generation of safe derivative assets (thumbnails and web previews) for uploaded citizen evidence attachments.

## Endpoints

### `POST /api/v1/evidence/validate-and-derive`
Validates an image or PDF payload, strips all EXIF/GPS/device metadata, auto-orients based on original EXIF flags, and generates safe WebP/JPEG thumbnails and preview derivatives.

- **Auth:** Bearer JWT required.
- **Request Body:** `EvidenceValidationRequest`
  - `filename`: string (e.g. `damage.jpg`)
  - `declared_mime_type`: string (e.g. `image/jpeg`)
  - `content_base64`: base64 encoded file data
  - `attachment_id`: optional UUID if persisting to existing attachment record
- **Response:** `200 OK` `EvidenceValidationResponse`
  - `is_valid`: bool
  - `verified_mime_type`: string
  - `canonical_extension`: string
  - `exif_stripped`: bool
  - `orientation_corrected`: bool
  - `original_dimensions`: `[width, height]`
  - `derivatives`: list of `EvidenceDerivativeItem` (thumbnail, preview, clean_full)
  - `storage_mode`: `"persisted"` or `"migration_pending"`

### `GET /api/v1/evidence/{attachment_id}/derivatives`
Returns derivative specifications and manifests for a given attachment.

- **Auth:** Bearer JWT required.
- **Response:** `200 OK` `AttachmentDerivativesResponse`
  - `attachment_id`: UUID
  - `derivatives`: list of `EvidenceDerivativeItem`
