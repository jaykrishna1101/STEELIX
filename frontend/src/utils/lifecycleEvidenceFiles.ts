import type { LifecycleEvidenceItem, VideoCapabilityStatus } from '../types/citizen'

export interface LifecycleSignedUrlResult {
  signed_url: string
  filename: string
  verified_mime_type: string
}

export interface StagedLifecycleUploadRow {
  localId: string
  file: File
  previewUrl: string | null
  progress: number
  status: 'uploading' | 'failed' | 'staged'
  error?: string
  stagedItem?: LifecycleEvidenceItem
}

export function formatEvidenceBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function validateClientLifecycleFile(
  file: File,
  options: {
    allowPdf: boolean
    maxImageMb: number
    video?: VideoCapabilityStatus
  },
): string | null {
  const mime = (file.type || '').toLowerCase()
  const name = file.name.toLowerCase()
  const isVideo = mime.startsWith('video/') || name.endsWith('.mp4') || name.endsWith('.webm')
  if (isVideo) {
    if (!options.video?.enabled) {
      return (
        options.video?.gated_reason ||
        'Video uploads are gated until dedicated private media sanitization is provisioned.'
      )
    }
    if (file.size > options.video.max_file_size_mb * 1024 * 1024) {
      return `Video exceeds ${options.video.max_file_size_mb} MB limit.`
    }
    return null
  }
  const allowedMimes = options.allowPdf
    ? ['image/jpeg', 'image/png', 'image/webp', 'application/pdf']
    : ['image/jpeg', 'image/png', 'image/webp']
  const allowedExts = options.allowPdf
    ? ['.jpg', '.jpeg', '.png', '.webp', '.pdf']
    : ['.jpg', '.jpeg', '.png', '.webp']

  const extOk = allowedExts.some((ext) => name.endsWith(ext))
  const mimeOk = !mime || allowedMimes.includes(mime) || mime === 'image/jpg'
  if (!extOk || !mimeOk) {
    return options.allowPdf
      ? 'Unsupported file type. Allowed: JPEG, PNG, WebP, or PDF.'
      : 'Unsupported image format. Allowed: JPEG, PNG, or WebP.'
  }
  if (file.size <= 0) return 'Selected file is empty.'
  if (file.size > options.maxImageMb * 1024 * 1024) {
    return `File exceeds the ${options.maxImageMb} MB limit.`
  }
  return null
}
