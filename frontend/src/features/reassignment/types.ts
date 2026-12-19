export interface ReassignGrievanceResponse {
  assignment_id: string
  grievance_id: string
  tracking_ref: string
  previous_officer_id: string | null
  new_officer_id: string
  reassignment_reason: string
  effective_from: string
}

export interface ReassignmentTimelineItem {
  assignment_id: string
  previous_officer_id: string | null
  assigned_officer_id: string | null
  assigned_by_user_id: string | null
  assignment_reason: string | null
  effective_from: string
  effective_to: string | null
  is_current: boolean
}

export interface ReassignmentHistoryResponse {
  grievance_id: string
  tracking_ref: string
  current_assigned_officer_id: string | null
  total_handoffs: number
  items: ReassignmentTimelineItem[]
}
