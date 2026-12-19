export interface AllowedTransitionOption {
  to_status: string
  label: string
  requires_reason: boolean
  supervisor_only: boolean
}

export interface AllowedTransitionsResponse {
  grievance_id: string
  tracking_ref: string
  current_status: string
  current_label: string
  version: number
  auto_resolution_allowed: boolean
  allowed_transitions: AllowedTransitionOption[]
}

export interface TransitionResponse {
  grievance_id: string
  tracking_ref: string
  from_status: string
  to_status: string
  status_label: string
  version: number
  status_history_id: string
  resolution_attempt_id?: string | null
  resolved_at: string | null
  closed_at: string | null
  updated_at: string
}
