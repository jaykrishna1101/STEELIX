import { getCurrentAccessToken } from '../../services/authService'
import { LokSunoApiError } from '../../services/loksunoApi'
import type {
  ActiveRunOperationsView,
  AdminAiCatalogResponse,
  AgentTemplateCreateInput,
  AgentTemplateSummary,
  AgentTemplateVersionRecord,
  AiActionApprovalRecord,
  AiTaskAssignmentRecord,
  ApplyDepartmentSplitRequest,
  ApprovalDecisionInput,
  ApprovalDecisionResponse,
  ClaimEmailIntakeResponse,
  CnnEvaluationReport,
  ConfirmOrCorrectRoutingInput,
  ConfirmOrCorrectRoutingResponse,
  CreateDepartmentRequest,
  CreateDepartmentResponse,
  CreateOfficerThreadInput,
  DepartmentAgentRecord,
  DepartmentAgentRevisionRecord,
  DepartmentAiThreadDetailResponse,
  DepartmentAiThreadSummary,
  DepartmentEmployeeDraftInput,
  DepartmentKnowledgeSearchResult,
  DepartmentKnowledgeSourceRecord,
  DepartmentSplitPlanView,
  DepartmentWorkExecutionRecord,
  DraftOutboundEmailInput,
  DraftValidationPreviewResponse,
  EmailIntakeItemView,
  IncidentLinkRecordView,
  IssueClaimTokenResponse,
  KnowledgeAccessClass,
  KnowledgeSourceType,
  MailboxConnectionView,
  MailboxSyncResponse,
  OAuthCallbackResponse,
  OAuthStartResponse,
  OfficerAiCapabilitiesResponse,
  OfficerChatTurnResponse,
  OfficerConvertIntakeResponse,
  OperationsDashboardResponse,
  OutboundEmailView,
  PreviewDepartmentSplitRequest,
  PublishEmployeeResponse,
  ReindexKnowledgeResponse,
  SendOfficerMessageInput,
  ServerRelatedIncidentSearchResult,
  StaffIncidentsOverviewResponse,
  StaffMailboxOverviewResponse,
  StaffSupervisorOverviewResponse,
  StaffTriageDetailResponse,
  StaffTriageQueueResponse,
  SupervisorCoordinateInput,
  SupervisorCoordinateResponse,
  ValidationIssue,
  WorkflowJobView,
} from './types'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() ?? ''

export class DepartmentAiValidationError extends LokSunoApiError {
  readonly issues: ValidationIssue[]

  constructor(status: number, message: string, issues: ValidationIssue[] = []) {
    super(status, message)
    this.issues = issues
  }
}

async function requestDepartmentAi<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = await getCurrentAccessToken()
  const headers = new Headers(init.headers)
  if (!headers.has('Content-Type') && init.body) {
    headers.set('Content-Type', 'application/json')
  }
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  const response = await fetch(`${API_BASE_URL}/api/v1${path}`, {
    ...init,
    headers,
  })

  if (!response.ok) {
    let message = `Request failed with status ${response.status}`
    let issues: ValidationIssue[] = []
    try {
      const payload = (await response.json()) as {
        detail?:
          | string
          | { message?: string; errors?: ValidationIssue[] }
          | Array<{ loc?: unknown[]; msg?: string }>
      }
      if (typeof payload.detail === 'string') {
        message = payload.detail
      } else if (payload.detail && !Array.isArray(payload.detail)) {
        message = payload.detail.message || message
        issues = Array.isArray(payload.detail.errors) ? payload.detail.errors : []
      } else if (Array.isArray(payload.detail)) {
        issues = payload.detail.map((entry) => ({
          field: Array.isArray(entry.loc) ? entry.loc.join('.') : 'payload',
          code: 'SCHEMA_VALIDATION_ERROR',
          message: entry.msg || 'Invalid value',
          severity: 'error' as const,
        }))
        message = issues.map((i) => i.message).join('; ') || message
      }
    } catch {
      // Keep status message fallback
    }
    if (issues.length > 0 || response.status === 422) {
      throw new DepartmentAiValidationError(response.status, message, issues)
    }
    throw new LokSunoApiError(response.status, message)
  }

  return (await response.json()) as T
}

export async function fetchAdminAiCatalog(): Promise<AdminAiCatalogResponse> {
  return requestDepartmentAi<AdminAiCatalogResponse>('/admin/ai/catalog')
}

export async function fetchAiTemplates(): Promise<AgentTemplateSummary[]> {
  return requestDepartmentAi<AgentTemplateSummary[]>('/admin/ai/templates')
}

export async function createAiTemplate(
  payload: AgentTemplateCreateInput,
): Promise<AgentTemplateSummary> {
  return requestDepartmentAi<AgentTemplateSummary>('/admin/ai/templates', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function createAiTemplateVersion(
  templateId: string,
  payload: AgentTemplateCreateInput['initial_version'],
): Promise<AgentTemplateVersionRecord> {
  return requestDepartmentAi<AgentTemplateVersionRecord>(
    `/admin/ai/templates/${templateId}/versions`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export async function fetchDepartmentAiEmployees(): Promise<DepartmentAgentRecord[]> {
  return requestDepartmentAi<DepartmentAgentRecord[]>('/admin/ai/employees')
}

export async function validateDepartmentAiDraft(
  draft: DepartmentEmployeeDraftInput,
): Promise<DraftValidationPreviewResponse> {
  return requestDepartmentAi<DraftValidationPreviewResponse>('/admin/ai/employees/validate', {
    method: 'POST',
    body: JSON.stringify(draft),
  })
}

export async function saveDepartmentAiDraft(
  departmentId: string,
  draft: DepartmentEmployeeDraftInput,
): Promise<DepartmentAgentRecord> {
  return requestDepartmentAi<DepartmentAgentRecord>(`/admin/ai/employees/${departmentId}`, {
    method: 'PUT',
    body: JSON.stringify(draft),
  })
}

export async function publishDepartmentAiEmployee(
  departmentId: string,
  publishNote: string,
  expectedDraftVersion?: number | null,
): Promise<PublishEmployeeResponse> {
  return requestDepartmentAi<PublishEmployeeResponse>(`/admin/ai/employees/${departmentId}/publish`, {
    method: 'POST',
    body: JSON.stringify({
      publish_note: publishNote,
      expected_draft_version: expectedDraftVersion ?? null,
    }),
  })
}

export async function fetchDepartmentAiRevisions(
  departmentId: string,
): Promise<DepartmentAgentRevisionRecord[]> {
  return requestDepartmentAi<DepartmentAgentRevisionRecord[]>(
    `/admin/ai/employees/${departmentId}/revisions`,
  )
}

export async function fetchOfficerAiCapabilities(
  departmentId?: string,
): Promise<OfficerAiCapabilitiesResponse> {
  const qs = departmentId ? `?department_id=${encodeURIComponent(departmentId)}` : ''
  return requestDepartmentAi<OfficerAiCapabilitiesResponse>(`/officer/ai/capabilities${qs}`)
}

export async function fetchOfficerAiThreads(
  departmentId?: string,
): Promise<DepartmentAiThreadSummary[]> {
  const qs = departmentId ? `?department_id=${encodeURIComponent(departmentId)}` : ''
  return requestDepartmentAi<DepartmentAiThreadSummary[]>(`/officer/ai/threads${qs}`)
}

export async function createOfficerAiThread(
  payload: CreateOfficerThreadInput,
): Promise<DepartmentAiThreadSummary> {
  return requestDepartmentAi<DepartmentAiThreadSummary>('/officer/ai/threads', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function fetchOfficerAiThreadDetail(
  threadId: string,
): Promise<DepartmentAiThreadDetailResponse> {
  return requestDepartmentAi<DepartmentAiThreadDetailResponse>(`/officer/ai/threads/${threadId}`)
}

export async function sendOfficerAiMessage(
  threadId: string,
  payload: SendOfficerMessageInput,
): Promise<OfficerChatTurnResponse> {
  return requestDepartmentAi<OfficerChatTurnResponse>(`/officer/ai/threads/${threadId}/messages`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function resumeOfficerAiRun(runId: string): Promise<OfficerChatTurnResponse> {
  return requestDepartmentAi<OfficerChatTurnResponse>(`/officer/ai/runs/${runId}/resume`, {
    method: 'POST',
  })
}

export async function fetchStaffTriageQueue(
  filterMode: 'all' | 'needs_review' | 'dispatched' | 'failed' = 'all',
  departmentId?: string,
): Promise<StaffTriageQueueResponse> {
  const params = new URLSearchParams({ filter_mode: filterMode })
  if (departmentId) {
    params.set('department_id', departmentId)
  }
  return requestDepartmentAi<StaffTriageQueueResponse>(`/officer/triage/queue?${params.toString()}`)
}

export async function fetchStaffTriageDetail(refOrId: string): Promise<StaffTriageDetailResponse> {
  return requestDepartmentAi<StaffTriageDetailResponse>(
    `/officer/triage/grievances/${encodeURIComponent(refOrId)}`,
  )
}

export async function triggerGrievanceClassification(
  refOrId: string,
  forceReclassify = true,
): Promise<StaffTriageDetailResponse> {
  return requestDepartmentAi<StaffTriageDetailResponse>(
    `/officer/triage/grievances/${encodeURIComponent(refOrId)}/classify`,
    {
      method: 'POST',
      body: JSON.stringify({ force_reclassify: forceReclassify }),
    },
  )
}

export async function submitRoutingReview(
  refOrId: string,
  payload: ConfirmOrCorrectRoutingInput,
): Promise<ConfirmOrCorrectRoutingResponse> {
  return requestDepartmentAi<ConfirmOrCorrectRoutingResponse>(
    `/officer/triage/grievances/${encodeURIComponent(refOrId)}/review`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export async function retryEmployeeDispatch(refOrId: string): Promise<StaffTriageDetailResponse> {
  return requestDepartmentAi<StaffTriageDetailResponse>(
    `/officer/triage/grievances/${encodeURIComponent(refOrId)}/retry-dispatch`,
    {
      method: 'POST',
    },
  )
}

export async function fetchStaffAiOverview(
  grievanceRefOrId?: string,
): Promise<StaffSupervisorOverviewResponse> {
  const qs = grievanceRefOrId
    ? `?grievance_ref_or_id=${encodeURIComponent(grievanceRefOrId)}`
    : ''
  return requestDepartmentAi<StaffSupervisorOverviewResponse>(`/officer/ai/overview${qs}`)
}

export async function executeDepartmentWorkItem(
  workItemId: string,
  forceRetry = false,
): Promise<DepartmentWorkExecutionRecord> {
  return requestDepartmentAi<DepartmentWorkExecutionRecord>(
    `/officer/ai/work-items/${encodeURIComponent(workItemId)}/execute`,
    {
      method: 'POST',
      body: JSON.stringify({ force_retry: forceRetry }),
    },
  )
}

export async function fetchSupervisorAssignments(
  grievanceRefOrId?: string,
): Promise<AiTaskAssignmentRecord[]> {
  const qs = grievanceRefOrId
    ? `?grievance_ref_or_id=${encodeURIComponent(grievanceRefOrId)}`
    : ''
  return requestDepartmentAi<AiTaskAssignmentRecord[]>(`/officer/ai/supervisor/assignments${qs}`)
}

export async function coordinateSupervisorTask(
  payload: SupervisorCoordinateInput,
): Promise<SupervisorCoordinateResponse> {
  return requestDepartmentAi<SupervisorCoordinateResponse>('/officer/ai/supervisor/coordinate', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function fetchAiApprovals(
  statusFilter = 'all',
  grievanceRefOrId?: string,
): Promise<AiActionApprovalRecord[]> {
  const params = new URLSearchParams({ status_filter: statusFilter })
  if (grievanceRefOrId) {
    params.set('grievance_ref_or_id', grievanceRefOrId)
  }
  return requestDepartmentAi<AiActionApprovalRecord[]>(`/officer/ai/approvals?${params.toString()}`)
}

export async function decideAiApproval(
  approvalId: string,
  payload: ApprovalDecisionInput,
): Promise<ApprovalDecisionResponse> {
  return requestDepartmentAi<ApprovalDecisionResponse>(
    `/officer/ai/approvals/${encodeURIComponent(approvalId)}/decide`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export async function fetchAdminMailboxes(): Promise<MailboxConnectionView[]> {
  return requestDepartmentAi<MailboxConnectionView[]>('/admin/ai/mailboxes')
}

export async function startDepartmentMailboxOAuth(payload: {
  department_id: string
  department_agent_id?: string | null
  redirect_uri?: string | null
}): Promise<OAuthStartResponse> {
  return requestDepartmentAi<OAuthStartResponse>('/admin/ai/mailboxes/oauth/start', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function completeDepartmentMailboxOAuthCallback(payload: {
  state: string
  code: string
  redirect_uri?: string | null
}): Promise<OAuthCallbackResponse> {
  return requestDepartmentAi<OAuthCallbackResponse>('/admin/ai/mailboxes/oauth/callback', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function renewDepartmentMailboxWatch(
  mailboxId: string,
): Promise<MailboxConnectionView> {
  return requestDepartmentAi<MailboxConnectionView>(
    `/admin/ai/mailboxes/${encodeURIComponent(mailboxId)}/watch-renew`,
    { method: 'POST' },
  )
}

export async function revokeDepartmentMailbox(
  mailboxId: string,
): Promise<MailboxConnectionView> {
  return requestDepartmentAi<MailboxConnectionView>(
    `/admin/ai/mailboxes/${encodeURIComponent(mailboxId)}/revoke`,
    { method: 'POST' },
  )
}

export async function fetchStaffMailboxOverview(params?: {
  department_id?: string
  grievance_id?: string
}): Promise<StaffMailboxOverviewResponse> {
  const qs = new URLSearchParams()
  if (params?.department_id) qs.set('department_id', params.department_id)
  if (params?.grievance_id) qs.set('grievance_id', params.grievance_id)
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return requestDepartmentAi<StaffMailboxOverviewResponse>(`/officer/ai/mailboxes/overview${suffix}`)
}

export async function syncDepartmentMailbox(mailboxId: string): Promise<MailboxSyncResponse> {
  return requestDepartmentAi<MailboxSyncResponse>(
    `/officer/ai/mailboxes/${encodeURIComponent(mailboxId)}/sync`,
    { method: 'POST' },
  )
}

export async function retryFailedEmailIntake(
  intakeItemId: string,
): Promise<EmailIntakeItemView> {
  return requestDepartmentAi<EmailIntakeItemView>(
    `/officer/ai/email-intake/${encodeURIComponent(intakeItemId)}/retry`,
    { method: 'POST' },
  )
}

export async function issueEmailIntakeClaimToken(
  intakeItemId: string,
  ttlHours = 72,
): Promise<IssueClaimTokenResponse> {
  return requestDepartmentAi<IssueClaimTokenResponse>(
    `/officer/ai/email-intake/${encodeURIComponent(intakeItemId)}/issue-claim-token`,
    {
      method: 'POST',
      body: JSON.stringify({ ttl_hours: ttlHours }),
    },
  )
}

export async function convertEmailIntakeToGrievance(
  intakeItemId: string,
  payload: {
    citizen_user_id: string
    jurisdiction_id?: string | null
    category_code?: string | null
    priority?: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL' | null
  },
): Promise<OfficerConvertIntakeResponse> {
  return requestDepartmentAi<OfficerConvertIntakeResponse>(
    `/officer/ai/email-intake/${encodeURIComponent(intakeItemId)}/convert`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export async function draftDepartmentOutboundEmail(
  payload: DraftOutboundEmailInput,
): Promise<OutboundEmailView> {
  return requestDepartmentAi<OutboundEmailView>('/officer/ai/email-outbound/draft', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function sendApprovedDepartmentEmail(
  outboundId: string,
): Promise<OutboundEmailView> {
  return requestDepartmentAi<OutboundEmailView>(
    `/officer/ai/email-outbound/${encodeURIComponent(outboundId)}/send`,
    { method: 'POST' },
  )
}

export async function reconcileUncertainDepartmentEmail(
  outboundId: string,
): Promise<OutboundEmailView> {
  return requestDepartmentAi<OutboundEmailView>(
    `/officer/ai/email-outbound/${encodeURIComponent(outboundId)}/reconcile`,
    { method: 'POST' },
  )
}

export async function claimCitizenEmailIntake(
  claimToken: string,
): Promise<ClaimEmailIntakeResponse> {
  return requestDepartmentAi<ClaimEmailIntakeResponse>('/citizen/email-intake/claim', {
    method: 'POST',
    body: JSON.stringify({ claim_token: claimToken }),
  })
}

export async function fetchAdminKnowledgeSources(
  departmentId?: string,
): Promise<DepartmentKnowledgeSourceRecord[]> {
  const qs = departmentId ? `?department_id=${encodeURIComponent(departmentId)}` : ''
  return requestDepartmentAi<DepartmentKnowledgeSourceRecord[]>(`/admin/ai/knowledge${qs}`)
}

export async function createAdminKnowledgeSource(payload: {
  department_id: string
  jurisdiction_id?: string | null
  source_key: string
  title: string
  source_type: KnowledgeSourceType
  content_body: string
  effective_from?: string | null
  effective_to?: string | null
  retention_until?: string | null
  access_classification: KnowledgeAccessClass
  cross_department_readable?: boolean
}): Promise<DepartmentKnowledgeSourceRecord> {
  return requestDepartmentAi<DepartmentKnowledgeSourceRecord>('/admin/ai/knowledge', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function updateAdminKnowledgeSource(
  sourceId: string,
  payload: {
    expected_version: number
    title?: string | null
    source_type?: KnowledgeSourceType | null
    content_body?: string | null
    access_classification?: KnowledgeAccessClass | null
  },
): Promise<DepartmentKnowledgeSourceRecord> {
  return requestDepartmentAi<DepartmentKnowledgeSourceRecord>(
    `/admin/ai/knowledge/${encodeURIComponent(sourceId)}`,
    {
      method: 'PUT',
      body: JSON.stringify(payload),
    },
  )
}

export async function revokeAdminKnowledgeSource(
  sourceId: string,
): Promise<DepartmentKnowledgeSourceRecord> {
  return requestDepartmentAi<DepartmentKnowledgeSourceRecord>(
    `/admin/ai/knowledge/${encodeURIComponent(sourceId)}/revoke`,
    { method: 'POST' },
  )
}

export async function deleteAdminKnowledgeSource(
  sourceId: string,
): Promise<DepartmentKnowledgeSourceRecord> {
  return requestDepartmentAi<DepartmentKnowledgeSourceRecord>(
    `/admin/ai/knowledge/${encodeURIComponent(sourceId)}`,
    { method: 'DELETE' },
  )
}

export async function reindexAdminKnowledgeSources(
  departmentId?: string,
): Promise<ReindexKnowledgeResponse> {
  const qs = departmentId ? `?department_id=${encodeURIComponent(departmentId)}` : ''
  return requestDepartmentAi<ReindexKnowledgeResponse>(`/admin/ai/knowledge/reindex${qs}`, {
    method: 'POST',
  })
}

export async function fetchStaffKnowledgeSources(
  departmentId: string,
): Promise<DepartmentKnowledgeSourceRecord[]> {
  return requestDepartmentAi<DepartmentKnowledgeSourceRecord[]>(
    `/officer/ai/knowledge/sources?department_id=${encodeURIComponent(departmentId)}`,
  )
}

export async function retrieveStaffKnowledgeCitations(payload: {
  department_id: string
  query: string
  top_k?: number
}): Promise<DepartmentKnowledgeSearchResult> {
  return requestDepartmentAi<DepartmentKnowledgeSearchResult>('/officer/ai/knowledge/retrieve', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function detectStaffRelatedIncidents(
  grievanceRefOrId: string,
  limit = 6,
): Promise<ServerRelatedIncidentSearchResult> {
  return requestDepartmentAi<ServerRelatedIncidentSearchResult>('/officer/ai/incidents/detect', {
    method: 'POST',
    body: JSON.stringify({ grievance_ref_or_id: grievanceRefOrId, limit }),
  })
}

export async function fetchStaffIncidentsOverview(params?: {
  grievance_id?: string
  department_id?: string
}): Promise<StaffIncidentsOverviewResponse> {
  const qs = new URLSearchParams()
  if (params?.grievance_id) qs.set('grievance_id', params.grievance_id)
  if (params?.department_id) qs.set('department_id', params.department_id)
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return requestDepartmentAi<StaffIncidentsOverviewResponse>(`/officer/ai/incidents/overview${suffix}`)
}

export async function proposeStaffIncidentLink(payload: {
  source_grievance_id: string
  target_grievance_id: string
  incident_title?: string | null
  match_type?: string
  similarity_score?: number | null
  signal_summary?: Record<string, unknown>
  explanation?: string
}): Promise<IncidentLinkRecordView> {
  return requestDepartmentAi<IncidentLinkRecordView>('/officer/ai/incidents/propose', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function decideStaffIncidentLink(
  linkId: string,
  decision: 'approve' | 'reject' | 'unlink',
  note = '',
): Promise<IncidentLinkRecordView> {
  return requestDepartmentAi<IncidentLinkRecordView>(
    `/officer/ai/incidents/links/${encodeURIComponent(linkId)}/decide`,
    {
      method: 'POST',
      body: JSON.stringify({ decision, note }),
    },
  )
}

export async function fetchCnnEvaluationReport(): Promise<CnnEvaluationReport> {
  return requestDepartmentAi<CnnEvaluationReport>('/officer/ai/incidents/cnn-evaluation')
}

export async function setEmployeeLifecycle(
  departmentId: string,
  payload: {
    action: 'pause' | 'resume'
    reason: string
    expected_draft_version?: number | null
  },
): Promise<DepartmentAgentRecord> {
  return requestDepartmentAi<DepartmentAgentRecord>(
    `/admin/ai/employees/${encodeURIComponent(departmentId)}/lifecycle`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export async function rollbackEmployeeRevision(
  departmentId: string,
  payload: {
    target_revision_id: string
    note?: string
    expected_draft_version?: number | null
  },
): Promise<DepartmentAgentRecord> {
  return requestDepartmentAi<DepartmentAgentRecord>(
    `/admin/ai/employees/${encodeURIComponent(departmentId)}/rollback`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export async function fetchAdminOperations(
  departmentId?: string,
): Promise<OperationsDashboardResponse> {
  const qs = departmentId ? `?department_id=${encodeURIComponent(departmentId)}` : ''
  return requestDepartmentAi<OperationsDashboardResponse>(`/admin/ai/operations${qs}`)
}

export async function fetchOfficerOperations(
  departmentId?: string,
): Promise<OperationsDashboardResponse> {
  const qs = departmentId ? `?department_id=${encodeURIComponent(departmentId)}` : ''
  return requestDepartmentAi<OperationsDashboardResponse>(`/officer/ai/operations${qs}`)
}

export async function cancelAiRun(
  runId: string,
  reason: string,
): Promise<ActiveRunOperationsView> {
  return requestDepartmentAi<ActiveRunOperationsView>(
    `/officer/ai/runs/${encodeURIComponent(runId)}/cancel`,
    {
      method: 'POST',
      body: JSON.stringify({ reason }),
    },
  )
}

export async function retryWorkflowJob(
  jobId: string,
  payload: { force?: boolean; reason: string },
): Promise<WorkflowJobView> {
  return requestDepartmentAi<WorkflowJobView>(
    `/officer/ai/jobs/${encodeURIComponent(jobId)}/retry`,
    {
      method: 'POST',
      body: JSON.stringify({ force: Boolean(payload.force), reason: payload.reason }),
    },
  )
}

export async function deadLetterWorkflowJob(
  jobId: string,
  reason: string,
): Promise<WorkflowJobView> {
  return requestDepartmentAi<WorkflowJobView>(
    `/officer/ai/jobs/${encodeURIComponent(jobId)}/dead-letter`,
    {
      method: 'POST',
      body: JSON.stringify({ reason }),
    },
  )
}

export async function createAdminDepartment(
  payload: CreateDepartmentRequest,
): Promise<CreateDepartmentResponse> {
  return requestDepartmentAi<CreateDepartmentResponse>('/admin/ai/departments', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function fetchDepartmentSplitPlans(): Promise<DepartmentSplitPlanView[]> {
  return requestDepartmentAi<DepartmentSplitPlanView[]>('/admin/ai/departments/splits')
}

export async function previewDepartmentSplit(
  payload: PreviewDepartmentSplitRequest,
): Promise<DepartmentSplitPlanView> {
  return requestDepartmentAi<DepartmentSplitPlanView>('/admin/ai/departments/splits/preview', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function applyDepartmentSplit(
  splitPlanId: string,
  payload: ApplyDepartmentSplitRequest,
): Promise<DepartmentSplitPlanView> {
  return requestDepartmentAi<DepartmentSplitPlanView>(
    `/admin/ai/departments/splits/${encodeURIComponent(splitPlanId)}/apply`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export async function importAdminKnowledgeFromUrl(payload: {
  department_id: string
  url: string
  title?: string
}): Promise<DepartmentKnowledgeSourceRecord> {
  return requestDepartmentAi<DepartmentKnowledgeSourceRecord>('/admin/ai/knowledge/import-url', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export interface CivicWebLookupResponse {
  query: string
  summary: string
  key_rules: string[]
  statutory_sla_hint?: string | null
  official_portal_hint?: string | null
  sources: string[]
  provider: string
  disclaimer: string
}

export async function queryCivicWebLookup(payload: {
  query: string
  department_name?: string
  locality?: string
}): Promise<CivicWebLookupResponse> {
  const token = await getCurrentAccessToken()
  const res = await fetch(`${API_BASE_URL}/api/v1/ai/case/civic-web-lookup`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    let detail = `Civic web lookup failed (${res.status})`
    try {
      const errBody = (await res.json()) as { detail?: string }
      if (typeof errBody.detail === 'string' && errBody.detail.trim()) {
        detail = errBody.detail
      }
    } catch {
      // Ignore parse error
    }
    throw new Error(detail)
  }
  return (await res.json()) as CivicWebLookupResponse
}
