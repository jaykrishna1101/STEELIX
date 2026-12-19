import { getCurrentAccessToken } from '../../services/authService'
import { LokSunoApiError } from '../../services/loksunoApi'
import type { BulkExecuteResponse, BulkPreviewResponse } from './types'

const API_BASE_URL = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

async function bulkFetch<T>(path: string, body: object): Promise<T> {
  const token = await getCurrentAccessToken()
  if (!token) throw new LokSunoApiError(401, 'Session expired')

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    let detail = 'Bulk assignment request failed'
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

export function previewBulkAssignment(payload: {
  grievance_ids: string[]
  assigned_officer_id: string
  assignment_reason: string
}): Promise<BulkPreviewResponse> {
  return bulkFetch<BulkPreviewResponse>(
    '/api/v1/officer/grievances/bulk-assign/preview',
    payload,
  )
}

export function executeBulkAssignment(payload: {
  grievance_ids: string[]
  assigned_officer_id: string
  assignment_reason: string
}): Promise<BulkExecuteResponse> {
  return bulkFetch<BulkExecuteResponse>(
    '/api/v1/officer/grievances/bulk-assign/execute',
    payload,
  )
}
