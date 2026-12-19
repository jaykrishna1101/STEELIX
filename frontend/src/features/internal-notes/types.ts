export type InternalNoteType =
  | 'INVESTIGATION'
  | 'SUPERVISOR_GUIDANCE'
  | 'ESCALATION'
  | 'HANDOFF'

export interface InternalNoteItem {
  id: string
  grievance_id: string
  author_user_id: string
  note_type: InternalNoteType
  note_body: string
  is_internal_only: true
  created_at: string
}

export interface InternalNotesListResponse {
  grievance_id: string
  tracking_ref: string
  storage_mode: 'database' | 'migration_pending'
  items: InternalNoteItem[]
}
