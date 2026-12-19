import { getCurrentAccessToken } from '../../services/authService'
import { LokSunoApiError } from '../../services/loksunoApi'
import type { InternalNoteItem, InternalNoteType, InternalNotesListResponse } from './types'

const API_BASE_URL = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

async function notesFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = await getCurrentAccessToken()
  if (!token) throw new LokSunoApiError(401, 'Session expired')

  const headers = new Headers(init.headers)
  headers.set('Authorization', `Bearer ${token}`)
  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(`${API_BASE_URL}${path}`, { ...init, headers })
  if (!response.ok) {
    let detail = 'Internal notes request failed'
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

export function fetchInternalNotes(refOrId: string): Promise<InternalNotesListResponse> {
  return notesFetch<InternalNotesListResponse>(
    `/api/v1/officer/grievances/${encodeURIComponent(refOrId)}/internal-notes`,
  )
}

export function createInternalNote(
  refOrId: string,
  payload: { note_type: InternalNoteType; note_body: string },
): Promise<InternalNoteItem> {
  return notesFetch<InternalNoteItem>(
    `/api/v1/officer/grievances/${encodeURIComponent(refOrId)}/internal-notes`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}
