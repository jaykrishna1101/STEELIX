import type {
  AccessCheckRequest,
  AccessCheckResponse,
  RolePermissionMatrixResponse,
  StaffProvisioningRequest,
  StaffProvisioningResponse,
} from './types'

import { API_V1_BASE, featureAuthFetch as authFetch } from '../sharedAuthFetch'

const API_BASE = API_V1_BASE

export async function fetchPermissionMatrix(): Promise<RolePermissionMatrixResponse> {
  const res = await authFetch(`${API_BASE}/access/matrix`)
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}))
    throw new Error(errorData.detail || `Failed to fetch permissions matrix (${res.status})`)
  }
  return res.json()
}

export async function checkAccessPermission(
  payload: AccessCheckRequest
): Promise<AccessCheckResponse> {
  const res = await authFetch(`${API_BASE}/access/check`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}))
    throw new Error(errorData.detail || `Access check failed (${res.status})`)
  }
  return res.json()
}

export async function provisionStaffRole(
  payload: StaffProvisioningRequest
): Promise<StaffProvisioningResponse> {
  const res = await authFetch(`${API_BASE}/access/provision-staff`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}))
    throw new Error(errorData.detail || `Staff provisioning failed (${res.status})`)
  }
  return res.json()
}
