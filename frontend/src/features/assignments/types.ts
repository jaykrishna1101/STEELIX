export interface DepartmentStaffCandidate {
  user_id: string
  display_name: string
  role: string
  department_id: string | null
  jurisdiction_id: string | null
  jurisdiction_name: string | null
}

export interface DepartmentStaffDirectoryResponse {
  department_id: string
  directory_mode: 'department_directory' | 'self_only_migration_pending'
  staff: DepartmentStaffCandidate[]
}

export interface AssignGrievanceResponse {
  assignment_id: string
  grievance_id: string
  tracking_ref: string
  department_id: string | null
  jurisdiction_id: string | null
  assigned_officer_id: string
  canonical_status: string
  assignment_reason: string | null
  effective_from: string
}
