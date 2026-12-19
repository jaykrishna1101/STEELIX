import type { LifecycleEvidenceItem } from '../../types/citizen'

export type SupervisorDecisionKind = 'APPROVE_RESOLUTION' | 'RETURN_TO_OFFICER' | 'CLOSE_CASE'
export type ReviewQueueFilterMode = 'pending_review' | 'reopened' | 'escalated' | 'all'
export type SupervisorDisputeDecisionKind = 'ACCEPT_REOPEN' | 'REJECT'
export type DisputeQueueFilterMode = 'pending' | 'reviewed' | 'all'

export interface SupervisorReviewQueueItem {
  id: string
  tracking_ref: string
  title: string
  canonical_status: string
  status_label: string
  priority: string
  version: number
  department_id: string | null
  department_name: string | null
  taluka_name: string | null
  assigned_officer_id: string | null
  sla_due_at: string | null
  updated_at: string
  latest_resolution_note?: string | null
  resolution_evidence_count?: number
}

export interface SupervisorReviewQueueResponse {
  filter_mode: ReviewQueueFilterMode
  total: number
  items: SupervisorReviewQueueItem[]
}

export interface SupervisorDecisionResponse {
  grievance_id: string
  tracking_ref: string
  decision: SupervisorDecisionKind
  from_status: string
  to_status: string
  status_label: string
  status_history_id: string
  resolved_at: string | null
  closed_at: string | null
  updated_at: string
}

export interface SupervisorDisputeQueueItem {
  dispute_id: string
  grievance_id: string
  tracking_ref: string
  title: string
  grievance_status: string
  grievance_status_at_dispute: string
  dispute_reason: string
  supporting_explanation: string | null
  review_status: string
  department_id: string | null
  department_name: string | null
  taluka_name: string | null
  review_decision_note: string | null
  related_status_history_id: string | null
  reviewed_at: string | null
  created_at: string
  resolution_attempt_id?: string | null
  dispute_evidence?: LifecycleEvidenceItem[]
  resolution_evidence?: LifecycleEvidenceItem[]
}

export interface SupervisorDisputeQueueResponse {
  filter_mode: DisputeQueueFilterMode
  total: number
  items: SupervisorDisputeQueueItem[]
}

export interface SupervisorDisputeDecisionResponse {
  dispute_id: string
  grievance_id: string
  tracking_ref: string
  decision: SupervisorDisputeDecisionKind
  review_status: string
  from_status: string
  to_status: string
  status_label: string
  status_history_id: string | null
  reviewed_at: string
  updated_at: string
}
