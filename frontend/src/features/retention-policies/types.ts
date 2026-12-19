export type DataCategory =
  | 'GRIEVANCE_CASE_DATA'
  | 'EVIDENCE_ATTACHMENTS'
  | 'CITIZEN_PII_PRIVATE_DETAILS'
  | 'AUDIT_LOGS'

export type RetentionAction = 'ARCHIVE' | 'PURGE_PII' | 'SOFT_DELETE' | 'IMMUTABLE_PRESERVE'

export interface RetentionPolicyItem {
  data_category: DataCategory
  retention_days: number
  retention_years_approx: number
  action_on_expiry: RetentionAction
  is_active: boolean
  legal_basis: string
}

export interface RetentionPoliciesListResponse {
  policies: RetentionPolicyItem[]
  active_holds_count: number
}

export interface RetentionSimulationRequest {
  data_category?: DataCategory
}

export interface RetentionSimulationResponse {
  data_category: DataCategory
  retention_days: number
  items_evaluated: number
  items_eligible_for_archival: number
  items_protected_by_hold: number
  simulation_timestamp: string
}

export interface RetentionExecutionRequest {
  data_category: DataCategory
}

export interface RetentionExecutionResponse {
  execution_id: string
  data_category: DataCategory
  items_archived: number
  items_held: number
  audit_storage_mode: 'persisted' | 'migration_pending'
}

export interface LegalHoldRequest {
  grievance_id: string
  attachment_id?: string | null
  hold_id?: string | null
  hold_reason: string
  is_active?: boolean
}

export interface LegalHoldResponse {
  hold_id: string
  grievance_id: string
  attachment_id?: string | null
  is_active: boolean
  storage_mode: 'persisted' | 'migration_pending'
}

export interface LegalHoldRecord {
  id: string
  grievance_id: string
  tracking_ref?: string | null
  attachment_id?: string | null
  hold_reason: string
  placed_by_user_id: string
  is_active: boolean
  created_at: string
  released_at?: string | null
}

export interface LegalHoldListResponse {
  items: LegalHoldRecord[]
  total: number
}

export interface StagedCleanupExecutionResponse {
  cleaned_count: number
  skipped_hold_count: number
  storage_errors: number
}
