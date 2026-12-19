export const ALLOWED_EVIDENCE_MIME_TYPES = [
  'image/jpeg',
  'image/png',
  'image/webp',
  'application/pdf',
] as const

export const ALLOWED_EVIDENCE_EXTENSIONS = ['jpg', 'jpeg', 'png', 'webp', 'pdf'] as const
export const MAX_EVIDENCE_FILE_SIZE_BYTES = 10 * 1024 * 1024
export const MAX_EVIDENCE_FILES_PER_GRIEVANCE = 5
export const EVIDENCE_INPUT_ACCEPT =
  '.jpg,.jpeg,.png,.webp,.pdf,image/jpeg,image/png,image/webp,application/pdf'

export type ClientEvidenceValidationError =
  | 'empty_file'
  | 'too_large'
  | 'invalid_type'
  | 'invalid_name'

export function validateClientEvidenceFile(file: File): ClientEvidenceValidationError | null {
  const name = file.name.trim()
  if (!name || name.includes('/') || name.includes('\\') || name.includes('..') || !name.includes('.')) {
    return 'invalid_name'
  }
  const ext = name.split('.').pop()?.toLowerCase().trim() ?? ''
  if (!ALLOWED_EVIDENCE_EXTENSIONS.includes(ext as (typeof ALLOWED_EVIDENCE_EXTENSIONS)[number])) {
    return 'invalid_type'
  }
  const normalizedMime = file.type.toLowerCase().trim()
  if (
    normalizedMime &&
    normalizedMime !== 'application/octet-stream' &&
    normalizedMime !== 'image/jpg' &&
    !ALLOWED_EVIDENCE_MIME_TYPES.includes(
      normalizedMime as (typeof ALLOWED_EVIDENCE_MIME_TYPES)[number],
    )
  ) {
    return 'invalid_type'
  }
  if (file.size <= 0) {
    return 'empty_file'
  }
  if (file.size > MAX_EVIDENCE_FILE_SIZE_BYTES) {
    return 'too_large'
  }
  return null
}

export function formatEvidenceBytes(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}
