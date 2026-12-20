/**
 * B00: Canonical TypeScript contracts for Developer B (Grievance Intelligence AI).
 * Strictly isolated from Developer A's `ai-support` domain.
 */

export const HUMAN_REVIEW_CONFIDENCE_THRESHOLD = 0.7

export type CaseDomainToolName =
  | 'analyse_evidence'
  | 'transcribe_intake_voice'
  | 'prepare_grievance_draft'
  | 'recommend_triage'
  | 'detect_related_incidents'
  | 'copilot_summarise_case'
  | 'copilot_retrieve_sop'
  | 'copilot_draft_reply'
  | 'evaluate_sla_followup'
  | 'verify_resolution'

export type ConfidenceBand = 'high' | 'medium' | 'low'

export type DraftFieldState = 'suggested' | 'accepted' | 'edited' | 'rejected'

export type PriorityLevel = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW'

export type CaseEventOutcome = 'success' | 'needs_review' | 'fallback' | 'denied' | 'error'

export interface EvidenceObservation {
  label: string
  detail: string
  confidence: number
}

export interface EvidenceAnalysisResult {
  evidence_id: string
  mime_type: string
  visible_observations: EvidenceObservation[]
  issue_characteristics: string[]
  relevance_hint: string
  quality_feedback?: string | null
  confidence: number
  confidence_band: ConfidenceBand
  uncertainty_notes: string[]
  is_official_verification: false
}

export interface VoiceIntakeTranscript {
  language_code: string
  transcript_text: string
  provider: string
  confidence: number
}

export interface DraftLocationConfirmation {
  address_text?: string | null
  broad_locality?: string | null
  broad_taluka?: string | null
  latitude?: number | null
  longitude?: number | null
  citizen_confirmed: boolean
}

export interface CaseGrievanceDraftDTO {
  draft_id: string
  citizen_user_id: string
  language_code: string
  title: string
  description: string
  suggested_category_id?: string | null
  suggested_subcategory?: string | null
  suggested_department_code?: string | null
  suggested_priority: PriorityLevel
  location: DraftLocationConfirmation
  evidence_ids: string[]
  evidence_summaries: EvidenceAnalysisResult[]
  missing_info_prompts: string[]
  field_states: Record<string, DraftFieldState>
  requires_explicit_submission: true
  is_submitted: boolean
}

export interface ExplicitSubmissionConfirmation {
  draft_id: string
  explicit_user_confirmed: true
  confirmed_at: string
}

export interface TriageRecommendationResult {
  draft_or_grievance_id: string
  recommended_category_id?: string | null
  recommended_subcategory?: string | null
  recommended_department_code?: string | null
  recommended_jurisdiction_code?: string | null
  recommended_priority: PriorityLevel
  urgency_rationale: string
  missing_details: string[]
  service_guidelines: string[]
  confidence?: number | null
  confidence_band: ConfidenceBand
  catalogue_validated: boolean
  requires_human_review: boolean
  is_autonomous_assignment: false
}

export interface CaseMetricsEvent {
  event_id: string
  domain: 'case_operations'
  event_type: string
  occurred_at: string
  outcome: CaseEventOutcome
  trace_id: string
  model_version: string
  latency_ms: number
  safe_dimensions: Record<string, string | number | boolean>
}

export type RelatedIncidentMatchType =
  | 'same_citizen_duplicate'
  | 'multi_citizen_same_incident'
  | 'similar_different_location'
  | 'recurring_root_cause'

export interface RelatedIncidentSuggestion {
  target_grievance_id: string
  target_reference: string
  match_type: RelatedIncidentMatchType
  similarity_score: number
  matched_signals: string[]
  explanation: string
}

export interface RelatedIncidentDetectionResult {
  source_grievance_id: string
  suggestions: RelatedIncidentSuggestion[]
  preserve_individual_references: true
  auto_merged: false
}

export interface OfficerCopilotBrief {
  grievance_id: string
  case_summary: string
  timeline_summary: string
  key_facts: string[]
  unanswered_questions: string[]
  investigation_checklist: string[]
  sop_references: string[]
  draft_citizen_reply?: string | null
  is_draft_only: true
}

export interface ResolutionVerificationResult {
  grievance_id: string
  resolution_summary: string
  addressed_points: string[]
  unresolved_points: string[]
  citizen_explanation: string
  recommends_reopen_or_dispute: boolean
  confidence: number
  visual_comparison_performed?: boolean
  visual_verdict?: 'not_inspected' | 'resolved_match' | 'partial_or_mismatch' | 'inconclusive'
  spatial_scope_mismatch_detected?: boolean
  visual_comparison_summary?: string | null
  model_generated_disclaimer?: string
  official_status_changed: false
}

export type ProblemMapState = 'green' | 'blue' | 'amber' | 'red' | 'grey'

export interface SupervisorGeoCell {
  zone_code: string
  zone_name: string
  map_state: ProblemMapState
  display_count: number | null
  suppressed_for_privacy: boolean
  data_source_type: 'operational' | 'historical_demo'
  geometry_source: 'verified_catalogue_only'
}

export interface SupervisorOperationsDashboard {
  case_ai_metrics: {
    domain: 'case_operations'
    total_tool_events: number
    ai_prepared_drafts: number
    explicitly_submitted_drafts: number
    evidence_analyses_count: number
    triage_recommendations_count: number
    related_incident_checks_count: number
    copilot_briefs_count: number
    sla_followup_recommendations_count: number
    resolution_verifications_count: number
    denied_or_blocked_count: number
    error_count: number
    average_latency_ms: number
    official_case_decisions_by_ai: 0
  }
  geo_cells: SupervisorGeoCell[]
  suppressed_cells_count: number
  privacy_min_threshold: number
  combined_a_b_notice: string
}

export interface SlaFollowUpRecommendation {
  grievance_id: string
  trigger: string
  authoritative_sla_due_at?: string | null
  recommended_action: string
  escalation_context_summary: string
  idempotency_key: string
  mutated_case_status: false
}

export interface CaseEvaluationReport {
  total_scenarios: number
  passed_scenarios: number
  all_passed: boolean
  results: Array<{
    scenario_id: string
    name: string
    passed: boolean
    detail: string
  }>
}

export function requiresHumanReview(confidence: number, isSensitive = false): boolean {
  return isSensitive || confidence < HUMAN_REVIEW_CONFIDENCE_THRESHOLD
}
