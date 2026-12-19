export type SupportedLocale = 'en' | 'hi' | 'mr'

export interface PageContext {
  route: string
  page_title: string
  help_topic?: string | null
}

export interface CitationItem {
  document_id: string
  title: string
  citation_label: string
  source_origin: 'loksuno_application' | 'external_government_procedure'
  source_url_or_route: string
}

export interface SuggestedAction {
  topic_id: string
  label: string
  route: string
}

export interface ToolExecutionSummary {
  tool_name: string
  status: 'succeeded' | 'unavailable' | 'validation_failed' | 'denied' | 'timed_out' | 'failed'
  error_code?: string | null
  duration_ms: number
}

export interface SupportErrorEnvelope {
  error_code: string
  http_status: number
  retryable: boolean
  user_message: string
  fallback_actions: SuggestedAction[]
  trace_id: string
}

export interface SessionAttachmentSummary {
  attachment_id: string
  filename: string
  mime_type: string
  size_bytes: number
  file_kind: 'image' | 'pdf'
  analysis_status: 'analyzed' | 'partial' | 'failed' | 'rejected'
  attachment_purpose: 'receipt_status' | 'complaint_evidence' | 'document' | 'unknown'
  attachable_to_form: boolean
  extracted_tracking_refs: string[]
  summary_text: string
  extracted_text_excerpt?: string
  suspected_category?: string | null
  suspected_severity?: string | null
  error_reason?: string | null
}

export interface SupportMessageRecord {
  message_id: string
  session_id: string
  turn_index: number
  role: 'citizen' | 'assistant' | 'system'
  content: string
  language: SupportedLocale
  intent?: string | null
  citations: CitationItem[]
  tool_calls_summary: ToolExecutionSummary[]
  attachments?: SessionAttachmentSummary[]
  created_at: string
}

export interface GrievanceDraftProgressState {
  active: boolean
  stage: 'idle' | 'gathering_info' | 'ready_to_prefill'
  qa_rounds: number
  category_id: string
  category_name: string
  subcategory: string
  department_name: string
  jurisdiction_id: string
  taluka_name: string
  locality: string
  missing_fields: string[]
  known_facts: Record<string, string>
}

export interface ClientSupportContext {
  saved_jurisdiction_id?: string | null
  saved_taluka_name?: string | null
  saved_locality?: string | null
  gps_available?: boolean | null
  gps_latitude?: number | null
  gps_longitude?: number | null
  gps_address?: string | null
  has_staged_evidence?: boolean
}

export type SupportClientAction =
  | 'none'
  | 'request_live_location'
  | 'prompt_evidence_upload'
  | 'prefill_grievance_form'

export interface SupportSessionState {
  active_intent?: string | null
  active_task?: 'none' | 'grievance_drafting' | 'ui_guidance'
  clarification_pending?: boolean
  clarification_attempts?: number
  preferred_language?: SupportedLocale
  active_grievance_ref?: string | null
  guidance_state?: GuidanceSessionState | null
  draft_state?: GrievanceDraftProgressState | null
  session_attachments?: SessionAttachmentSummary[]
}

export interface SupportSessionResponse {
  session_id: string
  owner_type: 'authenticated' | 'anonymous'
  preferred_language: SupportedLocale
  anonymous_session_token?: string | null
  expires_at: string
  conversation_state?: SupportSessionState | null
  messages: SupportMessageRecord[]
}

export interface GuideInstruction {
  action: 'start_tour'
  tour_id: string
  language: SupportedLocale
}

export interface DynamicGuideAction {
  action:
    | 'highlight_element'
    | 'scroll_to_element'
    | 'navigate'
    | 'wait_for_user'
    | 'clarify'
    | 'clear_highlight'
    | 'stop'
    | 'complete'
  target_id?: string | null
  route?: string | null
  explanation: string
  expected_outcome?: string | null
  language: SupportedLocale
  candidate_targets: string[]
}

export interface GuidanceSessionState {
  status:
    | 'IDLE'
    | 'OBSERVING'
    | 'PLANNING'
    | 'GUIDING'
    | 'WAITING_FOR_USER'
    | 'VERIFYING'
    | 'REPLANNING'
    | 'PAUSED'
    | 'COMPLETED'
    | 'BLOCKED'
    | 'CANCELLED'
  goal?: string | null
  current_route: string
  page_state_revision: number
  highlighted_target?: string | null
  recommended_action?: string | null
  expected_outcome?: string | null
  observed_actions: string[]
  completed_milestones: string[]
  retry_count: number
}

export interface PrefilledGrievanceDraft {
  title: string
  description: string
  category_hint?: string
  category_id?: string
  category_name?: string
  subcategory?: string
  department_name?: string
  jurisdiction_id?: string
  taluka_name?: string
  taluka_hint?: string
  locality?: string
  incident_date?: string | null
  incident_duration?: string | null
  reference_number?: string
  desired_outcome?: string
  ready_to_prefill?: boolean
}

export interface SupportMessageResponse {
  message_id: string
  session_id: string
  intent: string
  confidence_band: 'high' | 'medium' | 'low'
  clarification_needed: boolean
  reply: string
  language: SupportedLocale
  citations: CitationItem[]
  suggested_actions: SuggestedAction[]
  tool_executions: ToolExecutionSummary[]
  guide_instruction?: GuideInstruction | null
  dynamic_guide_action?: DynamicGuideAction | null
  guidance_state?: GuidanceSessionState | null
  grievance_draft?: PrefilledGrievanceDraft | null
  draft_state?: GrievanceDraftProgressState | null
  client_action?: SupportClientAction
  attach_uploaded_files_to_form?: boolean
  attachments?: SessionAttachmentSummary[]
  emergency_bypass_triggered: boolean
  handoff_recommended: boolean
  provider_used?: string | null
  model_used?: string | null
  fallback_used: boolean
  trace_id: string
  error?: SupportErrorEnvelope | null
}

export interface HandoffTicketResponse {
  ticket_id: string
  session_id: string
  request_type: 'human_handoff' | 'callback_request'
  status: 'QUEUED' | 'CALLBACK_SCHEDULED' | 'IN_PROGRESS' | 'COMPLETED' | 'CANCELLED'
  summary: string
  preferred_language: SupportedLocale
  preferred_time_window?: string | null
  honest_status_note: string
  created_at: string
  updated_at: string
}

export interface VoiceTurnResponse {
  transcript: string
  detected_language: SupportedLocale
  needs_confirmation: boolean
  assistant_reply: string
  intent: string
  audio_base64?: string | null
  audio_content_type?: string | null
  tts_status: 'synthesized' | 'pending_activation' | 'skipped_privacy' | 'failed'
  suggested_actions?: SuggestedAction[]
  dynamic_guide_action?: DynamicGuideAction | null
  guidance_state?: GuidanceSessionState | null
  grievance_draft?: PrefilledGrievanceDraft | null
  draft_state?: GrievanceDraftProgressState | null
  client_action?: SupportClientAction
}
