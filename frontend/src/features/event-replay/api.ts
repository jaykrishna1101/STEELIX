import type { HistoricalStateReconstruction, OperationalReplayResponse } from './types'

import { API_V1_BASE, featureAuthFetch as authFetch } from '../sharedAuthFetch'

const API_BASE = API_V1_BASE

export async function fetchOperationalTimeline(
  grievanceId: string
): Promise<OperationalReplayResponse> {
  const res = await authFetch(`${API_BASE}/replay/timeline/${grievanceId}`)
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}))
    throw new Error(errorData.detail || `Failed to fetch timeline (${res.status})`)
  }
  return res.json()
}

export async function fetchHistoricalState(
  grievanceId: string,
  asOf: string
): Promise<HistoricalStateReconstruction> {
  const res = await authFetch(
    `${API_BASE}/replay/state/${grievanceId}?as_of=${encodeURIComponent(asOf)}`
  )
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}))
    throw new Error(errorData.detail || `Failed to reconstruct state (${res.status})`)
  }
  return res.json()
}
