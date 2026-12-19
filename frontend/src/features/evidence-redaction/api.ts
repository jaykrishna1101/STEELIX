import type {
  AttachmentRedactionHistoryResponse,
  EvidencePreviewResponse,
  EvidenceRedactionRequest,
  EvidenceRedactionResponse,
} from './types'

import { API_V1_BASE, featureAuthFetch as authFetch } from '../sharedAuthFetch'

const API_BASE = API_V1_BASE

export async function fetchEvidencePreview(
  attachmentId: string
): Promise<EvidencePreviewResponse> {
  const res = await authFetch(`${API_BASE}/evidence/${encodeURIComponent(attachmentId)}/preview`)
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}))
    throw new Error(errorData.detail || `Failed to load evidence preview (${res.status})`)
  }
  return res.json()
}

export async function submitEvidenceRedaction(
  payload: EvidenceRedactionRequest
): Promise<EvidenceRedactionResponse> {
  const res = await authFetch(`${API_BASE}/evidence/redact`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}))
    throw new Error(errorData.detail || `Redaction failed (${res.status})`)
  }
  return res.json()
}

export async function getAttachmentRedactionHistory(
  attachmentId: string
): Promise<AttachmentRedactionHistoryResponse> {
  const res = await authFetch(`${API_BASE}/evidence/${attachmentId}/redactions`)
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}))
    throw new Error(errorData.detail || `Failed to fetch redactions (${res.status})`)
  }
  return res.json()
}
