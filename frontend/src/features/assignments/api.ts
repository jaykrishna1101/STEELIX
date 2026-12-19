import { getCurrentAccessToken } from '../../services/authService'
import { LokSunoApiError } from '../../services/loksunoApi'
import type { AssignGrievanceResponse, DepartmentStaffDirectoryResponse } from './types'

const API_BASE_URL = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

async function assignmentFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = await getCurrentAccessToken()
  if (!token) throw new LokSunoApiError(401, 'Session expired')

  const headers = new Headers(init.headers)
  headers.set('Authorization', `Bearer ${token}`)
  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(`${API_BASE_URL}${path}`, { ...init, headers })
  if (!response.ok) {
    let detail = 'Assignment request failed'
    try {
      const payload = (await response.json()) as { detail?: string }
      if (typeof payload.detail === 'string' && payload.detail.trim()) detail = payload.detail
    } catch {
      // ignore parse failure
    }
    throw new LokSunoApiError(response.status, detail)
  }
  return (await response.json()) as T
}

export function fetchDepartmentStaff(
  departmentId: string,
  jurisdictionId?: string | null,
): Promise<DepartmentStaffDirectoryResponse> {
  const params = jurisdictionId ? `?jurisdiction_id=${encodeURIComponent(jurisdictionId)}` : ''
  return assignmentFetch<DepartmentStaffDirectoryResponse>(
    `/api/v1/officer/departments/${encodeURIComponent(departmentId)}/staff${params}`,
  )
}

export function assignGrievanceToOfficer(
  refOrId: string,
  payload: {
    assigned_officer_id: string
    assignment_reason?: string
    jurisdiction_id?: string | null
  },
): Promise<AssignGrievanceResponse> {
  return assignmentFetch<AssignGrievanceResponse>(
    `/api/v1/officer/grievances/${encodeURIComponent(refOrId)}/assign`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}
