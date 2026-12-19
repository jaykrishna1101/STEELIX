export type EscalationTier = 'L1_WARNING' | 'L2_OVERDUE' | 'L2_CRITICAL_ACK'

export interface EscalationCandidateItem {
  grievance_id: string
  tracking_ref: string
  title: string
  canonical_status: string
  priority: string
  department_id: string | null
  department_name: string | null
  assigned_officer_id: string | null
  sla_due_at: string | null
  critical_ack_due_at: string | null
  escalation_tier: EscalationTier
  trigger_kind: string
  hours_remaining: number
  already_notified: boolean
}

export interface EscalationListResponse {
  evaluation_mode: 'persisted' | 'computed_migration_pending'
  total: number
  items: EscalationCandidateItem[]
}

export interface EscalationEvaluateResponse {
  evaluation_mode: 'persisted' | 'dry_run_migration_pending'
  evaluated_count: number
  newly_escalated_count: number
  duplicate_skipped_count: number
  items: EscalationCandidateItem[]
}
