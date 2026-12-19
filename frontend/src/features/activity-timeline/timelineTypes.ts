export type TimelineEventSource = 'status_history' | 'audit_event'
export type TimelineActorRole = 'citizen' | 'officer' | 'supervisor' | 'agent' | 'system'
export type TimelineEventType = 'STATUS_TRANSITION' | 'AUDIT_MILESTONE'
export type TimelineFilter = 'all' | 'status' | 'milestones'

export interface CitizenActivityEventItem {
  id: string
  source: TimelineEventSource
  occurred_at: string
  event_type: TimelineEventType
  status_code: string | null
  status_label: string | null
  actor_role: TimelineActorRole
  reason_code: string
  safe_note: string | null
  safe_details: Record<string, string | boolean | number>
}

export interface CitizenActivityTimelineResponse {
  grievance_id: string
  tracking_ref: string
  current_status: string
  current_status_label: string
  items: CitizenActivityEventItem[]
}
