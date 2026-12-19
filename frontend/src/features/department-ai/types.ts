export type ModelProviderId =
  | 'google_gemini'
  | 'openai_compatible'
  | 'anthropic'
  | 'local_vllm'

export type ScopeMode = 'department_all' | 'selected_jurisdictions'
export type AgentStatus = 'draft' | 'active' | 'paused'
export type PermissionMode = 'allow' | 'require_approval' | 'deny'
export type ConnectorType = 'mcp' | 'gmail' | 'webhook' | 'knowledge_base' | 'database'
export type VerificationStatus = 'unverified' | 'verified' | 'failed' | 'unavailable'
export type ApprovalMode = 'strict_human_approval' | 'low_risk_auto_propose'
export type EscalationRole = 'supervisor' | 'admin'

export interface OperationalLimits {
  max_steps_per_run: number
  max_tool_calls_per_run: number
  max_daily_runs: number
  max_tokens_per_run: number
  timeout_seconds: number
}

export interface EscalationPolicy {
  approval_mode: ApprovalMode
  require_human_approval_for: string[]
  escalation_role: EscalationRole
  sla_breach_escalate_minutes: number
  allow_auto_close_sensitive: boolean
  allow_auto_reject: boolean
  bypass_human_review_on_sensitive: boolean
}

export interface ToolGrantInput {
  tool_name: string
  permission_mode: PermissionMode
  scope_patterns: string[]
  constraints: Record<string, unknown>
}

export interface ToolGrantRecord extends ToolGrantInput {
  id?: string | null
}

export interface ConnectorBindingInput {
  connector_key: string
  connector_type: ConnectorType
  display_name: string
  endpoint_ref: string
  secret_ref: string | null
  scopes: string[]
  is_enabled: boolean
}

export interface ConnectorBindingRecord extends ConnectorBindingInput {
  id?: string | null
  verification_status: VerificationStatus
  last_health_check_at: string | null
  last_health_detail: string | null
}

export interface DepartmentReferenceOption {
  id: string
  source_department_id: string
  department_name: string
  service_scope: string | null
  jurisdiction_type: string | null
  is_exempt_24x7: boolean
  jurisdiction_ids: string[]
}

export interface JurisdictionReferenceOption {
  id: string
  jurisdiction_code: string
  name: string
  jurisdiction_level: string
}

export interface CategoryPolicySummary {
  category_id: string
  category_name: string
  responsible_department_id: string | null
  sensitive: boolean
  auto_resolution_allowed: boolean
}

export interface ProviderCatalogItem {
  provider_id: ModelProviderId
  display_name: string
  supported_models: string[]
  allows_custom_model_id: boolean
}

export interface CapabilityCatalogItem {
  capability_id: string
  label: string
  description: string
}

export interface ToolCatalogItem {
  tool_name: string
  display_name: string
  category: 'read' | 'propose' | 'communication' | 'escalation'
  risk_tier: 'low' | 'medium' | 'high'
  requires_human_approval: boolean
  supports_scope_patterns: boolean
  description: string
}

export interface AdminAiCatalogResponse {
  providers: ProviderCatalogItem[]
  capabilities: CapabilityCatalogItem[]
  tools: ToolCatalogItem[]
  departments: DepartmentReferenceOption[]
  jurisdictions: JurisdictionReferenceOption[]
  category_policies: CategoryPolicySummary[]
}

export interface AgentTemplateVersionRecord {
  id: string
  template_id: string
  version_number: number
  default_purpose: string
  default_instructions: string
  default_provider: ModelProviderId
  default_model: string
  default_capabilities: string[]
  default_tool_grants: ToolGrantRecord[]
  default_operational_limits: OperationalLimits
  default_escalation_policy: EscalationPolicy
  content_sha256: string
  created_by: string | null
  created_at: string
}

export interface AgentTemplateSummary {
  id: string
  template_key: string
  display_name: string
  description: string
  category_scope: string[]
  is_active: boolean
  latest_version: AgentTemplateVersionRecord | null
  created_at: string
  updated_at: string
}

export interface AgentTemplateCreateInput {
  template_key: string
  display_name: string
  description: string
  category_scope: string[]
  initial_version: {
    default_purpose: string
    default_instructions: string
    default_provider: ModelProviderId
    default_model: string
    default_capabilities: string[]
    default_tool_grants: ToolGrantInput[]
    default_operational_limits: OperationalLimits
    default_escalation_policy: EscalationPolicy
  }
}

export interface DepartmentEmployeeDraftInput {
  department_id: string
  template_id: string | null
  template_version_id: string | null
  employee_name: string
  purpose: string
  instructions: string
  model_provider: ModelProviderId
  model_name: string
  temperature: number
  scope_mode: ScopeMode
  jurisdiction_ids: string[]
  enabled_capabilities: string[]
  tool_grants: ToolGrantInput[]
  connector_bindings: ConnectorBindingInput[]
  operational_limits: OperationalLimits
  escalation_policy: EscalationPolicy
  status: AgentStatus
  expected_draft_version?: number | null
}

export interface DepartmentAgentRevisionRecord {
  id: string
  department_agent_id: string
  department_id: string
  revision_number: number
  source_draft_version?: number
  config_snapshot: Record<string, unknown>
  content_sha256: string
  publish_note: string
  published_by: string
  published_by_email: string | null
  published_at: string
}

export interface DepartmentAgentRecord {
  id: string
  department_id: string
  department_name: string
  source_department_id: string
  template_id: string | null
  template_version_id: string | null
  employee_name: string
  purpose: string
  instructions: string
  model_provider: ModelProviderId
  model_name: string
  temperature: number
  scope_mode: ScopeMode
  jurisdiction_ids: string[]
  resolved_jurisdictions: JurisdictionReferenceOption[]
  enabled_capabilities: string[]
  tool_grants: ToolGrantRecord[]
  connector_bindings: ConnectorBindingRecord[]
  operational_limits: OperationalLimits
  escalation_policy: EscalationPolicy
  status: AgentStatus
  draft_version: number
  active_published_revision_id: string | null
  active_published_revision: DepartmentAgentRevisionRecord | null
  updated_by: string | null
  created_at: string
  updated_at: string
}

export interface ValidationIssue {
  field: string
  code: string
  message: string
  severity: 'error' | 'warning'
}

export interface EffectivePermissionSummary {
  allowed_tools: string[]
  approval_required_tools: string[]
  denied_tools: string[]
  configured_connectors: number
  verified_connectors: number
  sensitive_auto_close_blocked: boolean
  sensitive_human_review_required: boolean
}

export interface DraftValidationPreviewResponse {
  valid: boolean
  publish_ready: boolean
  errors: ValidationIssue[]
  warnings: ValidationIssue[]
  department_id: string
  department_name: string
  resolved_jurisdictions: JurisdictionReferenceOption[]
  effective_prompt_preview: string
  effective_permissions: EffectivePermissionSummary
  content_sha256: string
}

export interface PublishEmployeeResponse {
  employee: DepartmentAgentRecord
  published_revision: DepartmentAgentRevisionRecord
}

export interface StaffConnectorCapabilityItem {
  connector_key: string
  connector_type: ConnectorType
  display_name: string
  scopes: string[]
  is_enabled: boolean
  verification_status: VerificationStatus
  last_health_check_at: string | null
  last_health_detail: string | null
}

export interface StaffRuntimeHealthSummary {
  status: 'healthy' | 'degraded' | 'unverified' | 'unavailable'
  detail: string
  source: 'persisted_health_check' | 'unverified_configuration' | 'no_runtime_telemetry'
  checked_at: string | null
}

export interface StaffToolCapabilityItem {
  tool_name: string
  display_name: string
  permission_mode: PermissionMode
  scope_patterns: string[]
  requires_human_approval: boolean
}

export interface DepartmentCapabilityView {
  department_id: string
  department_name: string
  source_department_id: string
  published: boolean
  employee_name: string | null
  purpose: string | null
  model_provider: ModelProviderId | null
  model_name: string | null
  scope_mode: ScopeMode | null
  jurisdictions: JurisdictionReferenceOption[]
  enabled_capabilities: string[]
  tool_grants: StaffToolCapabilityItem[]
  configured_connections: StaffConnectorCapabilityItem[]
  approval_requirements: EscalationPolicy | null
  published_revision_id: string | null
  published_revision_number: number | null
  published_at: string | null
  runtime_health: StaffRuntimeHealthSummary
}

export interface OfficerAiCapabilitiesResponse {
  actor_user_id: string
  staff_departments: DepartmentCapabilityView[]
}

export type RunStatus =
  | 'queued'
  | 'running'
  | 'interrupted'
  | 'waiting_for_input'
  | 'completed'
  | 'failed'
  | 'cancelled'

export interface CreateOfficerThreadInput {
  department_id: string
  title?: string
  grievance_ref_or_id?: string | null
}

export interface SendOfficerMessageInput {
  content: string
  grievance_ref_or_id?: string | null
  idempotency_key?: string | null
}

export interface ToolExecutionSummaryItem {
  call_id: string
  tool_name: string
  arguments_preview: Record<string, unknown>
  allowed: boolean
  policy_outcome: string
  summary: string
  output_preview: Record<string, unknown>
}

export interface ExecutionEventItem {
  seq_id: number
  event_type: string
  occurred_at: string
  safe_payload: Record<string, unknown>
}

export interface DepartmentAiRunRecord {
  id: string
  thread_id: string
  department_id: string
  published_revision_id: string
  published_revision_number: number
  workflow_run_id: string
  correlation_id: string
  status: RunStatus
  model_provider: string
  model_name: string
  steps_used: number
  tool_calls_used: number
  elapsed_active_ms?: number
  resumable?: boolean
  duration_ms: number | null
  error_code: string | null
  error_detail: string | null
  tool_summary: ToolExecutionSummaryItem[]
  started_at: string | null
  completed_at: string | null
  created_at: string
}

export interface DepartmentAiMessageRecord {
  id: string
  thread_id: string
  run_id: string | null
  role: 'officer' | 'assistant' | 'system'
  content: string
  tool_calls_summary: ToolExecutionSummaryItem[]
  created_at: string
}

export interface DepartmentAiThreadSummary {
  id: string
  department_id: string
  department_name: string
  title: string
  grievance_id: string | null
  grievance_ref: string | null
  latest_run_status: RunStatus | null
  created_at: string
  updated_at: string
}

export interface DepartmentAiThreadDetailResponse {
  thread: DepartmentAiThreadSummary
  messages: DepartmentAiMessageRecord[]
  runs: DepartmentAiRunRecord[]
  execution_events: ExecutionEventItem[]
}

export interface OfficerChatTurnResponse {
  thread_id: string
  run: DepartmentAiRunRecord
  officer_message: DepartmentAiMessageRecord
  assistant_message: DepartmentAiMessageRecord | null
  execution_events: ExecutionEventItem[]
}

export type ClassificationStatus = 'PENDING' | 'VALIDATED' | 'NEEDS_REVIEW' | 'FAILED'

export type ValidationOutcome =
  | 'VALIDATED'
  | 'INVALID_MAPPING'
  | 'AMBIGUOUS'
  | 'POLICY_RESTRICTED'
  | 'PROVIDER_FAILURE'

export type DispatchStatus =
  | 'NOT_ELIGIBLE'
  | 'DISPATCHED_TO_EMPLOYEE'
  | 'EMPLOYEE_MISSING'
  | 'EMPLOYEE_UNPUBLISHED'
  | 'EMPLOYEE_PAUSED'
  | 'EMPLOYEE_SCOPE_MISMATCH'
  | 'FAILED'

export type HumanReviewStatus = 'NONE' | 'PENDING' | 'CONFIRMED' | 'CORRECTED'

export type TriagePriorityLevel = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW'

export interface CatalogueCategoryEntry {
  category_id: string
  category_name: string
  subcategory: string
  responsible_department_id: string
  source_department_id: string
  department_name: string
  service_scope: string
  sla_days: number
  sensitive: boolean
  identity_hiding: boolean
  default_priority: TriagePriorityLevel
  auto_resolution_allowed: boolean
  policy_note: string
}

export interface CatalogueDepartmentEntry {
  department_id: string
  source_department_id: string
  department_name: string
  service_scope: string
  jurisdiction_ids: string[]
}

export interface CatalogueJurisdictionEntry {
  id: string
  jurisdiction_code: string
  name: string
  jurisdiction_level: string
}

export interface ClassificationCatalogue {
  catalogue_version: string
  categories: CatalogueCategoryEntry[]
  departments: CatalogueDepartmentEntry[]
  jurisdictions: CatalogueJurisdictionEntry[]
}

export interface GrievanceTriageRunRecord {
  id: string
  grievance_id: string
  tracking_ref: string
  grievance_title: string
  grievance_status: string
  grievance_version: number
  current_category_id: string
  current_department_id: string
  current_department_code: string | null
  current_department_name: string | null
  current_jurisdiction_id: string | null
  current_jurisdiction_name: string | null
  is_sensitive: boolean
  identity_hiding: boolean
  workflow_run_id: string
  workflow_job_id: string | null
  correlation_id: string
  idempotency_key: string
  classification_status: ClassificationStatus
  provider_name: string | null
  model_name: string | null
  prompt_version: string
  catalogue_version: string
  policy_version: string
  recommended_category_id: string | null
  recommended_subcategory: string | null
  recommended_department_id: string | null
  recommended_department_code: string | null
  recommended_jurisdiction_id: string | null
  recommended_jurisdiction_code: string | null
  recommended_priority: TriagePriorityLevel | null
  confidence: number | null
  confidence_band: 'high' | 'medium' | 'low' | null
  rationale: string
  uncertainty_reasons: string[]
  missing_details: string[]
  validation_outcome: ValidationOutcome
  validation_errors: string[]
  requires_human_review: boolean
  review_reasons: string[]
  dispatch_status: DispatchStatus
  target_department_agent_id: string | null
  target_agent_revision_id: string | null
  dispatched_work_item_id: string | null
  human_review_status: HumanReviewStatus
  reviewed_by_user_id: string | null
  reviewed_at: string | null
  review_note: string | null
  error_code: string | null
  error_detail: string | null
  created_at: string
  updated_at: string
}

export interface DepartmentWorkItemRecord {
  id: string
  grievance_id: string
  triage_run_id: string | null
  department_id: string
  department_agent_id: string | null
  pinned_revision_id: string | null
  workflow_run_id: string
  workflow_job_id: string | null
  jurisdiction_id: string | null
  priority: TriagePriorityLevel
  status:
    | 'QUEUED_FOR_EMPLOYEE'
    | 'ACKNOWLEDGED_BY_STAFF'
    | 'HANDLED'
    | 'BLOCKED_EMPLOYEE_UNAVAILABLE'
  blocked_reason: string | null
  safe_summary: string
  created_at: string
  updated_at: string
}

export interface TriageExecutionEventSummary {
  seq_id: number
  event_type: string
  actor_kind: string
  occurred_at: string
  safe_payload: Record<string, unknown>
}

export interface StaffTriageQueueResponse {
  items: GrievanceTriageRunRecord[]
  work_items: DepartmentWorkItemRecord[]
  catalogue: ClassificationCatalogue
}

export interface StaffTriageDetailResponse {
  triage_run: GrievanceTriageRunRecord | null
  work_item: DepartmentWorkItemRecord | null
  execution_events: TriageExecutionEventSummary[]
  catalogue: ClassificationCatalogue
}

export interface ConfirmOrCorrectRoutingInput {
  action: 'confirm' | 'correct'
  category_id?: string | null
  jurisdiction_id?: string | null
  priority?: TriagePriorityLevel | null
  review_note: string
  expected_version?: number | null
}

export interface ConfirmOrCorrectRoutingResponse {
  grievance_id: string
  tracking_ref: string
  category_id: string
  department_id: string
  jurisdiction_id: string | null
  priority: TriagePriorityLevel
  is_sensitive: boolean
  identity_hiding: boolean
  status: string
  version: number
  dispatch_status: DispatchStatus
  work_item_id: string | null
}

export type WorkItemStatus =
  | 'QUEUED_FOR_EMPLOYEE'
  | 'RUNNING'
  | 'WAITING_FOR_REVIEW'
  | 'COMPLETED'
  | 'FAILED'
  | 'BLOCKED_EMPLOYEE_UNAVAILABLE'
  | 'ACKNOWLEDGED_BY_STAFF'
  | 'HANDLED'

export type AssignmentStatus =
  | 'queued'
  | 'running'
  | 'waiting_children'
  | 'waiting_approval'
  | 'resume_due'
  | 'completed'
  | 'failed'
  | 'cancelled'
  | 'blocked'

export type ApprovalActionType =
  | 'PROPOSE_STATUS_TRANSITION'
  | 'PROPOSE_ASSIGNMENT'
  | 'DRAFT_CITIZEN_REPLY'
  | 'VERIFY_RESOLUTION'
  | 'CROSS_DEPT_DELEGATION'
  | 'SEND_DEPARTMENT_EMAIL'

export type ApprovalStatus =
  | 'PENDING'
  | 'APPROVED'
  | 'REJECTED'
  | 'EXPIRED'
  | 'EXECUTED'
  | 'FAILED'

export interface DepartmentWorkExecutionRecord {
  work_item: {
    id: string
    grievance_id: string
    triage_run_id: string | null
    department_id: string
    department_agent_id: string | null
    pinned_revision_id: string | null
    workflow_run_id: string
    workflow_job_id: string | null
    jurisdiction_id: string | null
    priority: TriagePriorityLevel
    status: WorkItemStatus
    blocked_reason: string | null
    safe_summary: string
    created_at: string
    updated_at: string
  }
  tracking_ref: string | null
  grievance_title: string | null
  grievance_status: string | null
  department_code: string | null
  department_name: string | null
  employee_name: string | null
  pinned_revision_number: number | null
  employee_run_id: string | null
  attempt_count: number
  result_summary: string | null
  error_code: string | null
  error_detail: string | null
  started_at: string | null
  completed_at: string | null
  tool_receipts: Array<Record<string, unknown>>
}

export interface AiTaskAssignmentRecord {
  id: string
  root_id: string
  parent_id: string | null
  depth: number
  assignment_kind: 'supervisor_root' | 'department_work' | 'consult'
  grievance_id: string | null
  tracking_ref: string | null
  work_item_id: string | null
  requester_user_id: string | null
  requester_role: string
  requester_department_id: string | null
  target_department_id: string
  target_department_code: string | null
  target_department_name: string | null
  target_jurisdiction_id: string | null
  target_department_agent_id: string | null
  pinned_revision_id: string | null
  pinned_revision_number: number | null
  workflow_run_id: string
  workflow_job_id: string | null
  employee_run_id: string | null
  correlation_id: string
  idempotency_key: string
  brief: string
  allowed_scope: Record<string, unknown>
  status: AssignmentStatus
  outcome: string | null
  outcome_detail: string | null
  result_summary: string | null
  executions: number
  restarts: number
  max_depth: number
  max_children: number
  max_steps: number
  max_tool_calls: number
  timeout_seconds: number
  children_spawned: number
  started_at: string | null
  last_activity_at: string
  finished_at: string | null
  created_at: string
  updated_at: string
}

export interface AiActionApprovalRecord {
  id: string
  assignment_id: string | null
  work_item_id: string | null
  run_id: string | null
  grievance_id: string
  tracking_ref: string | null
  department_id: string
  department_name: string | null
  jurisdiction_id: string | null
  requesting_agent_id: string | null
  requesting_employee_name: string | null
  requesting_revision_id: string | null
  requested_by_user_id: string | null
  tool_name: string
  action_type: ApprovalActionType
  target_table: string
  target_id: string
  action_payload: Record<string, unknown>
  action_digest: string
  expected_case_version: number
  scope_snapshot: Record<string, unknown>
  rationale: string
  status: ApprovalStatus
  expires_at: string
  decided_by_user_id: string | null
  decided_at: string | null
  decision_note: string | null
  executed_at: string | null
  execution_idempotency_key: string
  execution_result: Record<string, unknown> | null
  created_at: string
  updated_at: string
}

export interface SupervisorCoordinateInput {
  grievance_ref_or_id: string
  objective: string
  target_department_code?: string | null
  idempotency_key?: string | null
  max_depth?: number
  max_children?: number
  timeout_seconds?: number
}

export interface SupervisorCoordinateResponse {
  root_assignment: AiTaskAssignmentRecord
  child_assignments: AiTaskAssignmentRecord[]
  created_approvals: AiActionApprovalRecord[]
  execution_events: TriageExecutionEventSummary[]
}

export interface ApprovalDecisionInput {
  decision: 'approve' | 'reject'
  decision_note: string
  expected_case_version?: number | null
}

export interface ApprovalDecisionResponse {
  approval: AiActionApprovalRecord
  execution_performed: boolean
  resumed_work_item: DepartmentWorkExecutionRecord | null
  execution_events: TriageExecutionEventSummary[]
}

export interface StaffSupervisorOverviewResponse {
  work_items: DepartmentWorkExecutionRecord[]
  assignments: AiTaskAssignmentRecord[]
  approvals: AiActionApprovalRecord[]
  execution_events: TriageExecutionEventSummary[]
}

export type MailboxStatus =
  | 'pending_oauth'
  | 'connected'
  | 'revoked'
  | 'error'
  | 'disconnected'

export type EmailProcessingStatus =
  | 'STAGED'
  | 'TRIAGED'
  | 'AWAITING_CLAIM'
  | 'NEEDS_IDENTITY_REVIEW'
  | 'CONVERTED_TO_GRIEVANCE'
  | 'IGNORED_AUTO_REPLY'
  | 'NON_COMPLAINT'
  | 'FAILED_PROVIDER'
  | 'FAILED_ATTACHMENT'

export type EmailIdentityStatus =
  | 'UNCLAIMED'
  | 'CLAIM_TOKEN_ISSUED'
  | 'VERIFIED_OWNER'
  | 'OFFICER_REVIEW_REQUIRED'

export type OutboundSendStatus =
  | 'DRAFT'
  | 'PENDING_APPROVAL'
  | 'APPROVED'
  | 'SENDING'
  | 'SENT'
  | 'UNCERTAIN'
  | 'FAILED'
  | 'RECONCILED_ALREADY_SENT'
  | 'REJECTED'

export interface MailboxConnectionView {
  id: string
  department_id: string
  department_code: string | null
  department_name: string | null
  department_agent_id: string | null
  connector_binding_id: string | null
  provider: 'gmail_oauth'
  email_address: string | null
  oauth_scopes: string[]
  secret_ref: string
  status: MailboxStatus
  history_id: string | null
  watch_expiration: string | null
  watch_resource_id: string | null
  last_sync_at: string | null
  last_sync_error: string | null
  connected_at: string | null
  revoked_at: string | null
  updated_at: string
  oauth_configured: boolean
}

export interface OAuthStartResponse {
  mailbox_connection_id: string
  department_id: string
  authorization_url: string
  state: string
  expires_at: string
  oauth_configured: boolean
}

export interface OAuthCallbackResponse {
  mailbox: MailboxConnectionView
  watch_activated: boolean
}

export interface IntakeAttachmentView {
  id: string
  intake_item_id: string
  provider_attachment_id: string | null
  filename: string
  declared_mime_type: string | null
  verified_mime_type: string | null
  size_bytes: number
  sha256: string | null
  exif_stripped: boolean
  storage_object_key: string | null
  validation_status: 'VALIDATED' | 'REJECTED' | 'FAILED_FETCH'
  rejection_reason: string | null
  created_at: string
}

export interface EmailIntakeItemView {
  id: string
  mailbox_connection_id: string
  department_id: string
  department_code: string | null
  department_name: string | null
  provider_message_id: string
  provider_thread_id: string | null
  rfc822_message_id: string | null
  in_reply_to: string | null
  sender_email: string
  sender_name: string | null
  reply_to_email: string | null
  subject: string
  raw_body_sanitized: string
  safe_summary: string | null
  privacy_risk: 'NONE' | 'LOW' | 'HIGH'
  is_complaint: boolean | null
  is_auto_reply: boolean
  auto_reply_reason: string | null
  is_spoof_suspect: boolean
  auth_results_summary: string | null
  processing_status: EmailProcessingStatus
  identity_status: EmailIdentityStatus
  claim_expires_at: string | null
  claimed_by_user_id: string | null
  claimed_at: string | null
  grievance_id: string | null
  grievance_tracking_ref: string | null
  triage_run_id: string | null
  work_item_id: string | null
  classification_preview: Record<string, unknown> | null
  error_code: string | null
  error_detail: string | null
  received_at: string | null
  created_at: string
  attachments: IntakeAttachmentView[]
}

export interface MailboxSyncResponse {
  mailbox: MailboxConnectionView
  fetched_count: number
  staged_count: number
  deduplicated_count: number
  ignored_auto_reply_count: number
  failed_count: number
  cursor_reset_triggered: boolean
}

export interface IssueClaimTokenResponse {
  intake_item_id: string
  claim_expires_at: string
  claim_token: string
}

export interface ClaimEmailIntakeResponse {
  intake_item_id: string
  grievance_id: string
  tracking_ref: string
  identity_status: EmailIdentityStatus
  processing_status: EmailProcessingStatus
  triage_run_id: string | null
  work_item_id: string | null
}

export interface OfficerConvertIntakeResponse {
  intake_item_id: string
  grievance_id: string
  tracking_ref: string
  processing_status: EmailProcessingStatus
  triage_run_id: string | null
  work_item_id: string | null
}

export interface DraftOutboundEmailInput {
  mailbox_connection_id?: string | null
  grievance_id?: string | null
  intake_item_id?: string | null
  recipient_email?: string | null
  subject: string
  body_text: string
  rationale?: string
  propose_for_approval?: boolean
}

export interface OutboundEmailView {
  id: string
  mailbox_connection_id: string
  department_id: string
  grievance_id: string | null
  tracking_ref: string | null
  intake_item_id: string | null
  approval_id: string | null
  recipient_email: string
  subject: string
  body_text: string
  in_reply_to: string | null
  provider_thread_id: string | null
  rfc822_message_id: string
  provider_message_id: string | null
  idempotency_key: string
  send_status: OutboundSendStatus
  error_code: string | null
  error_detail: string | null
  sent_at: string | null
  created_at: string
}

export interface StaffMailboxOverviewResponse {
  mailbox: MailboxConnectionView | null
  intake_items: EmailIntakeItemView[]
  outbound_emails: OutboundEmailView[]
}

export type KnowledgeSourceType = 'procedure' | 'policy' | 'circular' | 'faq' | 'sla_rule'
export type KnowledgeAccessClass = 'public_policy' | 'department_private' | 'restricted_internal'
export type KnowledgeIngestionStatus =
  | 'pending'
  | 'indexed'
  | 'stale'
  | 'failed_provider'
  | 'revoked'
  | 'deleted'

export interface DepartmentKnowledgeSourceRecord {
  id: string
  department_id: string
  department_code: string | null
  department_name: string | null
  jurisdiction_id: string | null
  jurisdiction_name: string | null
  source_key: string
  title: string
  source_type: KnowledgeSourceType
  content_body: string
  content_sha256: string
  version: number
  effective_from: string | null
  effective_to: string | null
  retention_until: string | null
  access_classification: KnowledgeAccessClass
  cross_department_readable: boolean
  ingestion_status: KnowledgeIngestionStatus
  embedding_model: string | null
  embedding_version: string | null
  embedding_dimensions: number | null
  chunk_count: number
  is_active: boolean
  revoked_at: string | null
  deleted_at: string | null
  last_indexed_at: string | null
  last_error_code: string | null
  last_error_detail: string | null
  created_at: string
  updated_at: string
}

export interface KnowledgeCitation {
  source_id: string
  chunk_id: string
  department_id: string
  department_code: string | null
  source_key: string
  title: string
  source_type: KnowledgeSourceType
  version: number
  access_classification: KnowledgeAccessClass
  effective_from: string | null
  effective_to: string | null
  similarity_score: number
  excerpt: string
}

export interface DepartmentKnowledgeSearchResult {
  department_id: string
  query: string
  retrieval_mode: 'vector_rag' | 'unavailable' | 'no_indexed_sources'
  reliable: boolean
  notice: string
  embedding_model: string | null
  embedding_version: string | null
  degraded_reason: string | null
  cache_hit: boolean
  citations: KnowledgeCitation[]
}

export interface ReindexKnowledgeResponse {
  processed_sources: number
  indexed_sources: number
  failed_sources: number
  embedding_model: string | null
  embedding_version: string | null
  sources: DepartmentKnowledgeSourceRecord[]
}

export interface RelatedIncidentSuggestionView {
  target_grievance_id: string
  target_tracking_ref: string
  target_status: string
  target_sla_due_at: string | null
  target_category_id: string | null
  target_jurisdiction_name: string | null
  target_title: string
  match_type: string
  similarity_score: number
  semantic_similarity: number | null
  lexical_similarity: number
  image_similarity: number | null
  distance_meters: number | null
  hours_apart: number | null
  matched_signals: string[]
  explanation: string
  is_ai_suggestion: true
  caution_notice: string
}

export interface ServerRelatedIncidentSearchResult {
  source_grievance_id: string
  source_tracking_ref: string
  source_status: string
  source_sla_due_at: string | null
  candidate_pool_size: number
  semantic_mode: 'embedding_vector' | 'provider_unavailable'
  embedding_model: string | null
  embedding_version: string | null
  image_similarity_enabled: boolean
  image_similarity_reason: string
  degraded_reason: string | null
  preserve_individual_references: true
  suggestions: RelatedIncidentSuggestionView[]
}

export interface IncidentLinkRecordView {
  id: string
  incident_id: string
  incident_ref: string
  incident_title: string
  incident_status: string
  department_id: string
  grievance_id: string
  tracking_ref: string
  grievance_status: string
  grievance_sla_due_at: string | null
  source_grievance_id: string | null
  link_status: 'PROPOSED' | 'LINKED' | 'REJECTED' | 'UNLINKED'
  similarity_score: number | null
  match_type: string | null
  explanation: string | null
  signal_summary: Record<string, unknown>
  reviewed_by_user_id: string | null
  reviewed_at: string | null
  created_at: string
  updated_at: string
}

export interface CnnEvaluationReport {
  evaluator_name: string
  production_enabled: boolean
  decision: string
  threshold_used: number
  total_pairs: number
  true_positives: number
  false_positives: number
  false_negatives: number
  precision: number
  recall: number
  f1_score: number
  model_requirements: string[]
  observed_limitations: string[]
}

export interface StaffIncidentsOverviewResponse {
  links: IncidentLinkRecordView[]
  cnn_evaluation: CnnEvaluationReport
}

export interface ProviderHealthView {
  provider_id: string
  configured: boolean
  model_name: string | null
  status: 'configured' | 'unconfigured'
  detail: string
}

export interface EmployeeOperationsItem {
  department_id: string
  source_department_id: string
  department_name: string
  lifecycle_status: string
  employee_id: string | null
  employee_name: string | null
  status: string
  draft_version: number | null
  active_published_revision_id: string | null
  active_published_revision_number: number | null
  daily_runs_used: number
  max_daily_runs: number | null
  max_steps_per_run: number | null
  max_tool_calls_per_run: number | null
  timeout_seconds: number | null
}

export interface QueueHealthSummary {
  pending_jobs: number
  leased_jobs: number
  stale_leased_jobs: number
  failed_jobs: number
  dead_letter_jobs: number
  completed_jobs: number
  status: 'healthy' | 'degraded' | 'unavailable'
}

export interface WorkflowJobView {
  id: string
  job_type: string
  grievance_id: string | null
  tracking_ref: string | null
  department_id: string | null
  department_name: string | null
  status: string
  attempt_count: number
  last_error_code: string | null
  lease_until: string | null
  is_stale_lease: boolean
  updated_at: string
}

export interface ActiveRunOperationsView {
  run_id: string
  run_kind: string
  department_id: string
  department_name: string | null
  grievance_id: string | null
  tracking_ref: string | null
  status: string
  pinned_revision_id: string
  pinned_revision_number: number
  steps_used: number
  tool_calls_used: number
  error_code: string | null
  error_detail: string | null
  started_at: string | null
  created_at: string
}

export interface KnowledgeHealthSummary {
  total_sources: number
  indexed_sources: number
  stale_sources: number
  failed_sources: number
  revoked_sources: number
  status: 'healthy' | 'degraded' | 'empty'
}

export interface ConnectorHealthSummary {
  total_connectors: number
  verified_connectors: number
  failed_connectors: number
  unverified_connectors: number
  mailboxes_connected: number
  mailboxes_error: number
}

export interface RecentAuditItem {
  id: string
  actor_kind: string
  action: string
  target_table: string
  target_id: string
  outcome: string
  metadata: Record<string, unknown>
  created_at: string
}

export interface OperationsDashboardResponse {
  scope: 'platform_admin' | 'department_staff'
  providers: ProviderHealthView[]
  queue_health: QueueHealthSummary
  knowledge_health: KnowledgeHealthSummary
  connector_health: ConnectorHealthSummary
  employees: EmployeeOperationsItem[]
  failed_or_dead_letter_jobs: WorkflowJobView[]
  active_or_blocked_runs: ActiveRunOperationsView[]
  pending_approvals_count: number
  recent_audit_events: RecentAuditItem[]
}

export interface CreateJurisdictionMappingSpec {
  jurisdiction_code: string
  name: string
  jurisdiction_level: 'DISTRICT' | 'TALUKA' | 'WARD' | 'ZONE'
}

export interface CreateCategoryPolicySpec {
  category_id: string
  category_name: string
  subcategory: string
  default_assignee_label: string
  sla_days: number
  sensitive: boolean
  identity_hiding: boolean
  default_priority: TriagePriorityLevel
  auto_resolution_allowed: boolean
  policy_note: string
}

export interface CreateDepartmentRequest {
  source_department_id: string
  department_name: string
  service_scope: string
  jurisdiction_type: string
  is_exempt_24x7: boolean
  existing_jurisdiction_ids: string[]
  new_jurisdictions: CreateJurisdictionMappingSpec[]
  categories: CreateCategoryPolicySpec[]
  provision_template_id?: string | null
  employee_name?: string | null
  auto_publish_employee?: boolean
}

export interface CreateDepartmentResponse {
  department: DepartmentReferenceOption
  jurisdictions: JurisdictionReferenceOption[]
  categories: CategoryPolicySummary[]
  provisioned_employee: DepartmentAgentRecord | null
}

export interface SplitSuccessorSpec {
  source_department_id: string
  department_name: string
  service_scope: string
  jurisdiction_ids: string[]
  template_id?: string | null
  employee_name?: string | null
}

export interface SplitCategoryRoutingRule {
  category_id: string
  target_source_department_id: string
  jurisdiction_id?: string | null
}

export interface WorkItemMigrationDecision {
  work_item_id: string
  action: 'keep_pinned_on_source' | 'migrate_to_successor' | 'cancel'
  target_source_department_id?: string | null
}

export interface SplitConflictItem {
  code: string
  severity: 'error' | 'warning'
  entity_id: string | null
  message: string
}

export interface PreviewDepartmentSplitRequest {
  source_department_id: string
  effective_at: string
  successors: SplitSuccessorSpec[]
  routing_rules: SplitCategoryRoutingRule[]
  work_decisions: WorkItemMigrationDecision[]
}

export interface OpenWorkInventoryItem {
  work_item_id: string
  grievance_id: string
  status: string
  jurisdiction_id: string | null
  pinned_revision_id: string | null
  is_running: boolean
}

export interface DepartmentSplitPlanView {
  id: string
  source_department_id: string
  source_department_code: string | null
  source_department_name: string | null
  effective_at: string
  plan_status: 'DRAFT' | 'VALIDATED' | 'APPLIED' | 'FAILED' | 'CANCELLED'
  plan_version: number
  successors: SplitSuccessorSpec[]
  routing_rules: SplitCategoryRoutingRule[]
  work_decisions: WorkItemMigrationDecision[]
  open_work_inventory: {
    open_count?: number
    queued_count?: number
    running_count?: number
    waiting_approval_count?: number
    items?: OpenWorkInventoryItem[]
    [key: string]: unknown
  }
  conflicts: SplitConflictItem[]
  applied_summary: Record<string, unknown> | null
  applied_at: string | null
  created_at: string
}

export interface ApplyDepartmentSplitRequest {
  expected_plan_version: number
  idempotency_key: string
  work_decisions: WorkItemMigrationDecision[]
  retire_source_department: boolean
}
