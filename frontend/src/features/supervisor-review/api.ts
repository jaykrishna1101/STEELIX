import { getCurrentAccessToken } from '../../services/authService'
import { LokSunoApiError } from '../../services/loksunoApi'
import type {
  DisputeQueueFilterMode,
  ReviewQueueFilterMode,
  SupervisorDecisionKind,
  SupervisorDecisionResponse,
  SupervisorDisputeDecisionKind,
  SupervisorDisputeDecisionResponse,
  SupervisorDisputeQueueResponse,
  SupervisorReviewQueueResponse,
} from './types'

const API_BASE_URL = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

async function supervisorFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = await getCurrentAccessToken()
  if (!token) throw new LokSunoApiError(401, 'Session expired')

  const headers = new Headers(init.headers)
  headers.set('Authorization', `Bearer ${token}`)
  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(`${API_BASE_URL}${path}`, { ...init, headers })
  if (!response.ok) {
    let detail = 'Supervisor review request failed'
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

export function fetchSupervisorReviewQueue(
  filterMode: ReviewQueueFilterMode = 'pending_review',
): Promise<SupervisorReviewQueueResponse> {
  return supervisorFetch<SupervisorReviewQueueResponse>(
    `/api/v1/supervisor/review-queue?filter_mode=${encodeURIComponent(filterMode)}`,
  )
}

export function submitSupervisorDecision(
  refOrId: string,
  payload: {
    decision: SupervisorDecisionKind
    decision_note: string
    expected_version?: number
  },
): Promise<SupervisorDecisionResponse> {
  return supervisorFetch<SupervisorDecisionResponse>(
    `/api/v1/supervisor/grievances/${encodeURIComponent(refOrId)}/decision`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export function fetchSupervisorDisputes(
  filterMode: DisputeQueueFilterMode = 'pending',
): Promise<SupervisorDisputeQueueResponse> {
  return supervisorFetch<SupervisorDisputeQueueResponse>(
    `/api/v1/supervisor/disputes?filter_mode=${encodeURIComponent(filterMode)}`,
  )
}

export function submitSupervisorDisputeDecision(
  disputeId: string,
  payload: {
    decision: SupervisorDisputeDecisionKind
    decision_note: string
    expected_version?: number
  },
): Promise<SupervisorDisputeDecisionResponse> {
  return supervisorFetch<SupervisorDisputeDecisionResponse>(
    `/api/v1/supervisor/disputes/${encodeURIComponent(disputeId)}/decision`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}
