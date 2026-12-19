import { getCurrentAccessToken } from '../../services/authService'
import { LokSunoApiError } from '../../services/loksunoApi'
import type { EscalationEvaluateResponse, EscalationListResponse } from './types'

const API_BASE_URL = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

async function escalationFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = await getCurrentAccessToken()
  if (!token) throw new LokSunoApiError(401, 'Session expired')

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(init.headers ?? {}),
    },
  })
  if (!response.ok) {
    let detail = 'Escalation request failed'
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

export function fetchEscalations(tier?: string): Promise<EscalationListResponse> {
  const query = tier ? `?tier=${encodeURIComponent(tier)}` : ''
  return escalationFetch<EscalationListResponse>(`/api/v1/officer/escalations${query}`)
}

export function evaluateEscalations(): Promise<EscalationEvaluateResponse> {
  return escalationFetch<EscalationEvaluateResponse>('/api/v1/officer/escalations/evaluate', {
    method: 'POST',
  })
}
