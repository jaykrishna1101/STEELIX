# P5 — Evidence Redaction Workflow API Contract

## Purpose
Enforces privacy preservation on evidence media by redacting faces, license plates, identification numbers, or user-selected areas. The original media remains immutable in private storage, while a clean redacted derivative is produced and logged in an immutable redaction audit log.

## Endpoints

### `POST /api/v1/evidence/redact`
Applies irreversible visual redaction (solid black box, Gaussian blur, or pixelation) across specified bounding boxes on an image.

- **Auth:** Bearer JWT required (staff officer, supervisor, or submitting citizen).
- **Request Body:** `EvidenceRedactionRequest`
  - `attachment_id`: UUID
  - `reason`: string (minimum 3 chars)
  - `redaction_style`: `"SOLID_BLACK"` | `"BLUR"` | `"PIXELATE"`
  - `bounding_boxes`: list of `{ x: int, y: int, width: int, height: int }` (pixel coordinates)
  - `image_base64`: base64 encoded original image data
- **Response:** `200 OK` `EvidenceRedactionResponse`
  - `redaction_id`: UUID
  - `attachment_id`: UUID
  - `redacted_image_base64`: base64 encoded sanitized image
  - `boxes_applied`: int
  - `redacted_sha256`: string (hex)
  - `storage_mode`: `"persisted"` or `"migration_pending"`

### `GET /api/v1/evidence/{attachment_id}/redactions`
Lists historical redaction operations applied to an attachment.

- **Auth:** Bearer JWT required.
- **Response:** `200 OK` `AttachmentRedactionHistoryResponse`
