export type EventType =
  | 'STATUS_TRANSITION'
  | 'ASSIGNMENT'
  | 'ESCALATION'
  | 'AUDIT_ACTION'
  | 'NOTE_LOGGED'

export interface OperationalEventItem {
  event_id: string
  event_type: EventType
  timestamp: string
  actor_kind: string
  summary: string
  payload: Record<string, unknown>
  sequence_index: number
}

export interface OperationalReplayResponse {
  grievance_id: string
  tracking_ref: string
  events: OperationalEventItem[]
  total_events: number
  storage_mode: 'persisted' | 'in_memory' | 'migration_pending' | 'degraded'
}

export interface HistoricalStateReconstruction {
  grievance_id: string
  as_of_timestamp: string
  status_at_time: string
  assigned_officer_id?: string | null
  department_id?: string | null
  events_replayed: number
  last_event_applied?: string | null
}
