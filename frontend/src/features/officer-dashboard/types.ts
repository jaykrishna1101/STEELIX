export type StaffRole = 'officer' | 'supervisor' | 'admin'

export interface StaffScopeItem {
  assignment_id: string
  role: StaffRole
  department_id: string | null
  department_code: string | null
  department_name: string | null
  jurisdiction_id: string | null
  jurisdiction_name: string | null
  is_active: boolean
}

export interface OfficerContextResponse {
  user_id: string
  display_name: string | null
  email: string | null
  primary_role: StaffRole
  assignments: StaffScopeItem[]
  assigned_open_count: number
  assigned_overdue_count: number
  duplicate_coordinate_count?: number
}

export interface OfficerCaseSummary {
  id: string
  tracking_ref: string
  title: string
  canonical_status: string
  status_label: string
  priority: string
  category_name: string
  department_id: string | null
  department_name: string | null
  jurisdiction_id: string | null
  taluka_name: string | null
  locality: string
  is_sensitive: boolean
  identity_hiding: boolean
  sla_due_at: string | null
  critical_ack_due_at: string | null
  updated_at: string
}

export interface OfficerAssignedCasesResponse {
  items: OfficerCaseSummary[]
  total: number
  limit: intOrNumber
  offset: number
}

type intOrNumber = number
