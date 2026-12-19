import { getCurrentAccessToken } from '../../services/authService'
import { LokSunoApiError } from '../../services/loksunoApi'
import type { OfficerAssignedCasesResponse, OfficerContextResponse } from './types'

const API_BASE_URL = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

async function officerFetch<T>(path: string): Promise<T> {
  const token = await getCurrentAccessToken()
  if (!token) {
    throw new LokSunoApiError(401, 'Session expired')
  }

  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      headers: {
        Authorization: `Bearer ${token}`,
      },
    })
  } catch {
    throw new LokSunoApiError(0, 'Unable to reach LokSuno API')
  }

  if (!response.ok) {
    let detail = 'Officer workspace request failed'
    try {
      const payload = (await response.json()) as { detail?: string }
      if (typeof payload.detail === 'string' && payload.detail.trim()) {
        detail = payload.detail
      }
    } catch {
      // ignore non-json payload
    }
    throw new LokSunoApiError(response.status, detail)
  }

  return (await response.json()) as T
}

export function fetchOfficerContext(): Promise<OfficerContextResponse> {
  return officerFetch<OfficerContextResponse>('/api/v1/officer/me')
}

export function fetchOfficerAssignedCases(params?: {
  status?: string
  priority?: string
  q?: string
}): Promise<OfficerAssignedCasesResponse> {
  const query = new URLSearchParams()
  if (params?.status) query.set('status', params.status)
  if (params?.priority) query.set('priority', params.priority)
  if (params?.q?.trim()) query.set('q', params.q.trim())
  const suffix = query.toString() ? `?${query.toString()}` : ''
  return officerFetch<OfficerAssignedCasesResponse>(`/api/v1/officer/assigned-cases${suffix}`)
}
