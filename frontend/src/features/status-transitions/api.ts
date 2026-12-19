import { getCurrentAccessToken } from '../../services/authService'
import { LokSunoApiError, uploadMultipartWithProgress } from '../../services/loksunoApi'
import type {
  EvidenceSignedUrlResponse,
  LifecycleEvidenceItem,
  LifecycleSignedUrlResponse,
  OfficerResolutionContextResponse,
  ResolutionAttemptSummary,
} from '../../types/citizen'
import type { AllowedTransitionsResponse, TransitionResponse } from './types'

const API_BASE_URL = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = await getCurrentAccessToken()
  if (!token) throw new LokSunoApiError(401, 'Session expired')

  const headers = new Headers(init.headers)
  headers.set('Authorization', `Bearer ${token}`)
  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(`${API_BASE_URL}${path}`, { ...init, headers })
  if (!response.ok) {
    let detail = 'Transition request failed'
    try {
      const payload = (await response.json()) as { detail?: string }
      if (typeof payload.detail === 'string' && payload.detail.trim()) detail = payload.detail
    } catch {
      // ignore non-json
    }
    throw new LokSunoApiError(response.status, detail)
  }
  return (await response.json()) as T
}

export function fetchAllowedTransitions(refOrId: string): Promise<AllowedTransitionsResponse> {
  return requestJson<AllowedTransitionsResponse>(
    `/api/v1/officer/grievances/${encodeURIComponent(refOrId)}/allowed-transitions`,
  )
}

export function commitStatusTransition(
  refOrId: string,
  payload: {
    to_status: string
    reason_code?: string
    safe_note?: string
    expected_version?: number
    resolution_attempt_id?: string
    staged_evidence_ids?: string[]
  },
): Promise<TransitionResponse> {
  return requestJson<TransitionResponse>(
    `/api/v1/officer/grievances/${encodeURIComponent(refOrId)}/status`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export function fetchOfficerResolutionContext(
  refOrId: string,
): Promise<OfficerResolutionContextResponse> {
  return requestJson<OfficerResolutionContextResponse>(
    `/api/v1/officer/grievances/${encodeURIComponent(refOrId)}/resolution-context`,
  )
}

export function ensurePendingResolutionAttempt(
  refOrId: string,
): Promise<ResolutionAttemptSummary> {
  return requestJson<ResolutionAttemptSummary>(
    `/api/v1/officer/grievances/${encodeURIComponent(refOrId)}/resolution-attempts`,
    { method: 'POST' },
  )
}

export function stageOfficerResolutionEvidence(
  refOrId: string,
  attemptId: string,
  file: File,
  onProgress?: (percent: number) => void,
): Promise<LifecycleEvidenceItem> {
  return uploadMultipartWithProgress<LifecycleEvidenceItem>(
    `/api/v1/officer/grievances/${encodeURIComponent(refOrId)}/resolution-attempts/${encodeURIComponent(attemptId)}/evidence`,
    file,
    onProgress,
  )
}

export function deleteStagedOfficerResolutionEvidence(
  refOrId: string,
  attemptId: string,
  evidenceId: string,
): Promise<void> {
  return getCurrentAccessToken().then(async (token) => {
    if (!token) throw new LokSunoApiError(401, 'Session expired')
    const resp = await fetch(
      `${API_BASE_URL}/api/v1/officer/grievances/${encodeURIComponent(refOrId)}/resolution-attempts/${encodeURIComponent(attemptId)}/evidence/${encodeURIComponent(evidenceId)}`,
      {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${token}` },
      },
    )
    if (!resp.ok) {
      throw new LokSunoApiError(resp.status, 'Unable to remove staged resolution evidence')
    }
  })
}

export function requestStaffLifecycleSignedUrl(
  refOrId: string,
  evidenceId: string,
): Promise<LifecycleSignedUrlResponse> {
  return requestJson<LifecycleSignedUrlResponse>(
    `/api/v1/officer/grievances/${encodeURIComponent(refOrId)}/lifecycle-evidence/${encodeURIComponent(evidenceId)}/signed-url`,
    { method: 'POST' },
  )
}

export function requestStaffComplaintAttachmentSignedUrl(
  refOrId: string,
  attachmentId: string,
): Promise<EvidenceSignedUrlResponse> {
  return requestJson<EvidenceSignedUrlResponse>(
    `/api/v1/officer/grievances/${encodeURIComponent(refOrId)}/attachments/${encodeURIComponent(attachmentId)}/signed-url`,
    { method: 'POST' },
  )
}
