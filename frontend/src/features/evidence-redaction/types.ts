export type RedactionStyle = 'SOLID_BLACK' | 'BLUR' | 'PIXELATE'

export interface BoundingBox {
  x: number
  y: number
  width: number
  height: number
}

export interface EvidenceRedactionRequest {
  attachment_id: string
  reason: string
  redaction_style: RedactionStyle
  bounding_boxes: BoundingBox[]
  image_base64?: string
}

export interface EvidencePreviewResponse {
  attachment_id: string
  grievance_id: string
  mime_type: string
  width: number
  height: number
  sha256: string
  image_base64: string
}

export interface EvidenceRedactionResponse {
  redaction_id: string
  attachment_id: string
  redacted_image_base64: string
  boxes_applied: number
  redacted_sha256: string
  storage_mode: 'persisted' | 'in_memory' | 'migration_pending'
}

export interface RedactionEventRecord {
  id: string
  attachment_id: string
  redacted_by_user_id: string
  reason: string
  redaction_style: string
  boxes_count: number
  created_at: string
}

export interface AttachmentRedactionHistoryResponse {
  attachment_id: string
  events: RedactionEventRecord[]
  storage_mode: 'persisted' | 'migration_pending'
}
