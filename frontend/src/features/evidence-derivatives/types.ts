export type DerivativeType = 'THUMBNAIL' | 'PREVIEW' | 'CLEAN_FULL' | 'REDACTED'

export interface DerivativeSpec {
  derivative_type: DerivativeType
  mime_type: string
  width: number
  height: number
  file_size_bytes: number
  sha256: string
  content_base64?: string | null
  storage_object_key?: string | null
}

export interface EvidenceValidationRequest {
  filename: string
  declared_mime_type?: string | null
  content_base64: string
  attachment_id?: string | null
}

export interface EvidenceValidationResponse {
  is_valid: boolean
  verified_mime_type: string
  canonical_extension: string
  original_size_bytes: number
  original_dimensions?: [number, number] | null
  exif_stripped: boolean
  orientation_corrected: boolean
  derivatives: DerivativeSpec[]
  storage_mode: 'persisted' | 'in_memory' | 'migration_pending'
}

export interface AttachmentDerivativesResponse {
  attachment_id: string
  derivatives: DerivativeSpec[]
  storage_mode: 'persisted' | 'migration_pending'
}
