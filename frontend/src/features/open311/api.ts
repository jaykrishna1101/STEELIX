import { getCurrentAccessToken } from '../../services/authService'
import type {
  Open311CreateRequest,
  Open311CreatedResponse,
  Open311RequestStatusResponse,
  Open311ServiceItem,
} from './types'

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000'

async function authHeaders(): Promise<HeadersInit> {
  const token = await getCurrentAccessToken()
  return {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  }
}

export async function fetchOpen311Services(): Promise<Open311ServiceItem[]> {
  const res = await fetch(`${API_BASE_URL}/api/v1/open311/services.json`)
  if (!res.ok) {
    throw new Error(`Failed to fetch Open311 services: ${res.statusText}`)
  }
  return res.json()
}

export async function createOpen311Request(
  payload: Open311CreateRequest,
): Promise<Open311CreatedResponse[]> {
  const headers = await authHeaders()
  const res = await fetch(`${API_BASE_URL}/api/v1/open311/requests.json`, {
    method: 'POST',
    headers,
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const errorText = await res.text()
    throw new Error(`Open311 ingestion failed (${res.status}): ${errorText}`)
  }
  return res.json()
}

export async function fetchOpen311RequestStatus(
  serviceRequestId: string,
): Promise<Open311RequestStatusResponse[]> {
  const res = await fetch(
    `${API_BASE_URL}/api/v1/open311/requests/${encodeURIComponent(serviceRequestId)}.json`,
  )
  if (!res.ok) {
    const errorText = await res.text()
    throw new Error(`Open311 status query failed (${res.status}): ${errorText}`)
  }
  return res.json()
}
