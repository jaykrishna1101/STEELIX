import type {
  AttachmentDerivativesResponse,
  EvidenceValidationRequest,
  EvidenceValidationResponse,
} from './types'

import { API_V1_BASE, featureAuthFetch as authFetch } from '../sharedAuthFetch'

const API_BASE = API_V1_BASE

export async function validateAndDeriveEvidence(
  payload: EvidenceValidationRequest
): Promise<EvidenceValidationResponse> {
  const res = await authFetch(`${API_BASE}/evidence/validate-and-derive`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}))
    throw new Error(errorData.detail || `Validation failed (${res.status})`)
  }
  return res.json()
}

export async function getAttachmentDerivatives(
  attachmentId: string
): Promise<AttachmentDerivativesResponse> {
  const res = await authFetch(`${API_BASE}/evidence/${attachmentId}/derivatives`)
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}))
    throw new Error(errorData.detail || `Failed to fetch derivatives (${res.status})`)
  }
  return res.json()
}
