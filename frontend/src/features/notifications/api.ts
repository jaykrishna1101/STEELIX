import type {
  EnqueueNotificationRequest,
  OutboxDispatchResponse,
  OutboxListResponse,
  OutboxNotificationItem,
  SuppressionListResponse,
  SuppressionRequest,
  SuppressionResponse,
} from './types'

import { API_V1_BASE, featureAuthFetch as authFetch } from '../sharedAuthFetch'

const API_BASE = API_V1_BASE

export async function fetchOutboxList(): Promise<OutboxListResponse> {
  const res = await authFetch(`${API_BASE}/notifications/outbox`)
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}))
    throw new Error(errorData.detail || `Failed to fetch outbox list (${res.status})`)
  }
  return res.json()
}

export async function triggerOutboxDispatch(): Promise<OutboxDispatchResponse> {
  const res = await authFetch(`${API_BASE}/notifications/dispatch-outbox`, {
    method: 'POST',
  })
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}))
    throw new Error(errorData.detail || `Dispatch cycle failed (${res.status})`)
  }
  return res.json()
}

export async function enqueueNotification(
  payload: EnqueueNotificationRequest
): Promise<OutboxNotificationItem> {
  const res = await authFetch(`${API_BASE}/notifications/enqueue`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}))
    throw new Error(errorData.detail || `Enqueue failed (${res.status})`)
  }
  return res.json()
}

export async function addSuppression(
  payload: SuppressionRequest
): Promise<SuppressionResponse> {
  const res = await authFetch(`${API_BASE}/notifications/suppress`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}))
    throw new Error(errorData.detail || `Suppression registration failed (${res.status})`)
  }
  return res.json()
}

export async function fetchSuppressions(): Promise<SuppressionListResponse> {
  const res = await authFetch(`${API_BASE}/notifications/suppressions`)
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}))
    throw new Error(errorData.detail || `Failed to load suppressions (${res.status})`)
  }
  return res.json()
}
