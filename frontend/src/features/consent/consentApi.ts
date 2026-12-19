import { getCurrentAccessToken } from '../../services/authService'
import { LokSunoApiError } from '../../services/loksunoApi'
import type {
  ConsentListResponse,
  ConsentPurpose,
  ConsentRecord,
} from './consentTypes'

const API_BASE_URL = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

async function consentRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = await getCurrentAccessToken()
  if (!token) {
    throw new LokSunoApiError(401, 'Your session has expired. Please sign in again.')
  }

  const headers = new Headers(init.headers)
  headers.set('Authorization', `Bearer ${token}`)
  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers,
    })
  } catch {
    throw new LokSunoApiError(
      0,
      'Unable to reach the LokSuno server. Please verify the API service is running.',
    )
  }

  if (!response.ok) {
    let message = 'Request failed. Please review your input and try again.'
    try {
      const errBody = (await response.json()) as { detail?: unknown }
      if (typeof errBody.detail === 'string' && errBody.detail.trim()) {
        message = errBody.detail
      }
    } catch {
      // Ignore non-JSON error responses
    }
    throw new LokSunoApiError(response.status, message)
  }

  return (await response.json()) as T
}

export function fetchMyConsents(): Promise<ConsentListResponse> {
  return consentRequest<ConsentListResponse>('/api/v1/me/consents')
}

export function grantMyConsent(payload: {
  purpose: ConsentPurpose
  consent_version: string
  context_note?: string
}): Promise<ConsentRecord> {
  return consentRequest<ConsentRecord>('/api/v1/me/consents', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function revokeMyConsent(consentId: string, reason?: string): Promise<ConsentRecord> {
  return consentRequest<ConsentRecord>(`/api/v1/me/consents/${encodeURIComponent(consentId)}/revoke`, {
    method: 'POST',
    body: JSON.stringify({ reason: reason ?? null }),
  })
}
