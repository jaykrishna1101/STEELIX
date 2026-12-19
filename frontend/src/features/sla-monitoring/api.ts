import { getCurrentAccessToken } from '../../services/authService'
import { LokSunoApiError } from '../../services/loksunoApi'
import type { SlaBreakdownResponse } from './types'

const API_BASE_URL = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

export async function fetchGrievanceSlaBreakdown(refOrId: string): Promise<SlaBreakdownResponse> {
  const token = await getCurrentAccessToken()
  if (!token) throw new LokSunoApiError(401, 'Session expired')

  const response = await fetch(
    `${API_BASE_URL}/api/v1/officer/grievances/${encodeURIComponent(refOrId)}/sla`,
    {
      headers: { Authorization: `Bearer ${token}` },
    },
  )
  if (!response.ok) {
    let detail = 'SLA lookup failed'
    try {
      const payload = (await response.json()) as { detail?: string }
      if (typeof payload.detail === 'string' && payload.detail.trim()) detail = payload.detail
    } catch {
      // ignore non-json
    }
    throw new LokSunoApiError(response.status, detail)
  }
  return (await response.json()) as SlaBreakdownResponse
}
