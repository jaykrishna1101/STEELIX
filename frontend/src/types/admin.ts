export type AdminUserType = 'Admin' | 'Citizen' | 'Officer'
export type AdminUserStatus = 'Active' | 'Inactive' | 'Pending'

export interface AdminSessionStatus {
  is_admin: boolean
  user_id: string
  email: string | null
}

export interface AdminSummary {
  total_users: number
  total_officers: number
  active_officers: number
}

export interface AdminUserListItem {
  user_id: string
  display_name: string
  email: string
  user_type: AdminUserType
  department_id: string | null
  department_name: string | null
  jurisdiction_id: string | null
  jurisdiction_name: string | null
  status: AdminUserStatus
  assignment_id: string | null
  created_at: string
}

export interface AdminUserListResponse {
  items: AdminUserListItem[]
  total: number
  limit: number
  offset: number
}

export interface AdminDepartmentOption {
  id: string
  source_department_id: string
  department_name: string
}

export interface AdminJurisdictionOption {
  id: string
  jurisdiction_code: string
  name: string
  jurisdiction_level: string
}

export interface AdminOptionsResponse {
  departments: AdminDepartmentOption[]
  jurisdictions: AdminJurisdictionOption[]
}

export interface AdminAppointOfficerPayload {
  user_id: string
  source_department_id: string
  jurisdiction_code: string
}

export interface AdminInviteOfficerPayload {
  email: string
  display_name?: string
  source_department_id: string
  jurisdiction_code: string
}

export interface AdminOfficerActionResponse {
  assignment_id: string
  user_id: string
  email: string | null
  role: 'officer'
  status: 'APPOINTED' | 'INVITED_AND_APPOINTED'
  message: string
}
