import { getCurrentAccessToken } from '../../services/authService'
import { LokSunoApiError } from '../../services/loksunoApi'
import type { CitizenActivityTimelineResponse } from './timelineTypes'

const API_BASE_URL = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

export async function fetchGrievanceTimeline(
  refOrId: string,
): Promise<CitizenActivityTimelineResponse> {
  const token = await getCurrentAccessToken()
  if (!token) {
    throw new LokSunoApiError(401, 'Your session has expired. Please sign in again.')
  }

  let response: Response
  try {
    response = await fetch(
      `${API_BASE_URL}/api/v1/grievances/${encodeURIComponent(refOrId)}/timeline`,
      {
        headers: {
          Authorization: `Bearer ${token}`,
        },
      },
    )
  } catch {
    throw new LokSunoApiError(
      0,
      'Unable to reach the LokSuno server. Please verify the API service is running.',
    )
  }

  if (!response.ok) {
    let message = 'Unable to load activity timeline.'
    try {
      const errBody = (await response.json()) as { detail?: unknown }
      if (typeof errBody.detail === 'string' && errBody.detail.trim()) {
        message = errBody.detail
      }
    } catch {
      // Ignore non-JSON bodies
    }
    throw new LokSunoApiError(response.status, message)
  }

  return (await response.json()) as CitizenActivityTimelineResponse
}
