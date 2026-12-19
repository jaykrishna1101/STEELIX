export interface BulkPreviewItemResult {
  grievance_id: string
  tracking_ref: string | null
  eligible: boolean
  reason: string
}

export interface BulkPreviewResponse {
  assigned_officer_id: string
  total_requested: number
  eligible_count: number
  ineligible_count: number
  items: BulkPreviewItemResult[]
}

export interface BulkExecuteItemResult {
  grievance_id: string
  tracking_ref: string | null
  outcome: 'assigned' | 'skipped' | 'failed'
  assignment_id: string | null
  message: string
}

export interface BulkExecuteResponse {
  assigned_officer_id: string
  total_requested: number
  assigned_count: number
  skipped_count: number
  failed_count: number
  items: BulkExecuteItemResult[]
}
