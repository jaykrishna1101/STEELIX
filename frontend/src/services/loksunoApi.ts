import type {
  CategoryMasterItem,
  CitizenCorrectionHistoryResponse,
  CitizenHeatmapResponse,
  CitizenMapLayersResponse,
  CitizenMessageKind,
  CitizenOutstandingWorkResponse,
  CitizenProfile,
  CitizenResolutionViewResponse,
  ConversationPageResponse,
  CorrectionRequestItem,
  CreateGrievancePayload,
  DepartmentCatalogItem,
  DepartmentServiceAreasResponse,
  EvidenceSignedUrlResponse,
  GrievanceAttachmentItem,
  GrievanceDetail,
  GrievanceDisputeItem,
  GrievanceFilterGroup,
  GrievanceListResponse,
  GrievanceMessageItem,
  JurisdictionItem,
  LanguageCode,
  LifecycleEvidenceItem,
  LifecycleSignedUrlResponse,
  AreaSearchResponse,
  AreaShapeKind,
  ForwardGeocodeResponse,
  GeoJsonPolygonGeometry,
  MarkMessageReadResponse,
  OfficerCorrectionQueueResponse,
  RadiusPresetMetres,
  RadiusSearchResponse,
  ResolutionFeedbackItem,
  ResolutionFeedbackOverviewResponse,
  ReverseGeocodeResponse,
  TemporalDataSource,
  TemporalGeoViewResponse,
  TimeGrain,
  UpdateCitizenProfilePayload,
} from '../types/citizen'
import type {
  AuditComparisonFilters,
  AuditComparisonResponse,
  DepartmentPerformanceFilters,
  DepartmentPerformanceResponse,
  DepartmentScorecardsResponse,
  HistoricalTrendsResponse,
  OfficerQueueCaseCardItem,
  OfficerQueueFilters,
  OfficerWorkQueueResponse,
  OfficerWorkloadCalendarFilters,
  OfficerWorkloadCalendarResponse,
  OfficerWorkloadFilters,
  OfficerWorkloadResponse,
  PivotDrilldownResponse,
  PivotFilters,
  PivotReportResponse,
  ScorecardFilters,
  TrendsFilters,
} from '../types/officer'
import { getCurrentAccessToken } from './authService'

const API_BASE_URL = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

export class LokSunoApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'LokSunoApiError'
    this.status = status
  }
}

async function authorizedFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const token = await getCurrentAccessToken()
  if (!token) {
    throw new LokSunoApiError(401, 'Your session has expired. Please sign in again.')
  }

  const headers = new Headers(init.headers)
  headers.set('Authorization', `Bearer ${token}`)
  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers,
    })
  } catch {
    throw new LokSunoApiError(
      0,
      'Unable to reach the LokSuno server. Please verify the API service is running.',
    )
  }

  if (!response.ok) {
    let message = 'Request failed. Please review your input and try again.'
    try {
      const errBody = (await response.json()) as { detail?: unknown }
      if (typeof errBody.detail === 'string' && errBody.detail.trim()) {
        message = errBody.detail
      } else if (Array.isArray(errBody.detail) && errBody.detail.length > 0) {
        const first = errBody.detail[0] as { msg?: unknown }
        if (typeof first?.msg === 'string') {
          message = first.msg
        }
      }
    } catch {
      // Ignore non-JSON error bodies
    }
    throw new LokSunoApiError(response.status, message)
  }

  return response
}

async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await authorizedFetch(path, init)
  return (await response.json()) as T
}

export async function fetchMyProfile(): Promise<CitizenProfile> {
  return apiRequest<CitizenProfile>('/api/v1/me/profile')
}

export async function updateMyProfile(
  payload: UpdateCitizenProfilePayload,
): Promise<CitizenProfile> {
  return apiRequest<CitizenProfile>('/api/v1/me/profile', {
    method: 'PUT',
    body: JSON.stringify(payload),
  })
}

export async function fetchCategoryCatalog(): Promise<CategoryMasterItem[]> {
  return apiRequest<CategoryMasterItem[]>('/api/v1/catalog/categories')
}

export async function fetchJurisdictionCatalog(): Promise<JurisdictionItem[]> {
  return apiRequest<JurisdictionItem[]>('/api/v1/catalog/jurisdictions')
}

export async function createGrievance(
  payload: CreateGrievancePayload,
  idempotencyKey?: string,
): Promise<GrievanceDetail> {
  const key =
    idempotencyKey?.trim() ||
    (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : `web-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`)
  return apiRequest<GrievanceDetail>('/api/v1/grievances', {
    method: 'POST',
    headers: { 'Idempotency-Key': key },
    body: JSON.stringify(payload),
  })
}

export async function fetchMyGrievances(
  statusFilter: GrievanceFilterGroup = 'all',
): Promise<GrievanceListResponse> {
  const qs = new URLSearchParams({ status_filter: statusFilter })
  return apiRequest<GrievanceListResponse>(`/api/v1/grievances?${qs.toString()}`)
}

export async function fetchGrievanceDetail(refOrId: string): Promise<GrievanceDetail> {
  return apiRequest<GrievanceDetail>(`/api/v1/grievances/${encodeURIComponent(refOrId)}`)
}

function parseReceiptFilename(contentDisposition: string | null, fallbackRef: string): string {
  if (contentDisposition) {
    const match = /filename="([^"]+)"/i.exec(contentDisposition)
    if (match?.[1]?.trim()) {
      return match[1].trim()
    }
  }
  const safeRef = fallbackRef.replace(/[^A-Za-z0-9_-]/g, '-') || 'grievance'
  return `LokSuno-Receipt-${safeRef}.pdf`
}

export async function downloadGrievanceReceipt(
  refOrId: string,
): Promise<{ blob: Blob; filename: string }> {
  const response = await authorizedFetch(
    `/api/v1/grievances/${encodeURIComponent(refOrId)}/receipt.pdf`,
    {
      headers: {
        Accept: 'application/pdf',
      },
    },
  )
  const blob = await response.blob()
  const filename = parseReceiptFilename(response.headers.get('Content-Disposition'), refOrId)
  return { blob, filename }
}

function parseErrorBodyMessage(rawText: string): string {
  let message = 'Request failed. Please review your input and try again.'
  try {
    const errBody = JSON.parse(rawText) as { detail?: unknown }
    if (typeof errBody.detail === 'string' && errBody.detail.trim()) {
      message = errBody.detail
    } else if (Array.isArray(errBody.detail) && errBody.detail.length > 0) {
      const first = errBody.detail[0] as { msg?: unknown }
      if (typeof first?.msg === 'string') {
        message = first.msg
      }
    }
  } catch {
    // Ignore non-JSON error payloads
  }
  return message
}

export async function fetchGrievanceEvidence(
  grievanceId: string,
): Promise<GrievanceAttachmentItem[]> {
  return apiRequest<GrievanceAttachmentItem[]>(
    `/api/v1/grievances/${encodeURIComponent(grievanceId)}/evidence`,
  )
}

export async function uploadMultipartWithProgress<T>(
  path: string,
  file: File,
  onProgress?: (percent: number) => void,
): Promise<T> {
  const token = await getCurrentAccessToken()
  if (!token) {
    throw new LokSunoApiError(401, 'Your session has expired. Please sign in again.')
  }

  const formData = new FormData()
  formData.append('file', file)
  const url = `${API_BASE_URL}${path}`

  return new Promise<T>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', url, true)
    xhr.setRequestHeader('Authorization', `Bearer ${token}`)

    if (xhr.upload && onProgress) {
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && event.total > 0) {
          onProgress(Math.min(99, Math.round((event.loaded / event.total) * 100)))
        }
      }
    }

    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress?.(100)
        try {
          resolve(JSON.parse(xhr.responseText) as T)
        } catch {
          reject(new LokSunoApiError(502, 'Invalid server response after evidence upload.'))
        }
        return
      }
      reject(new LokSunoApiError(xhr.status, parseErrorBodyMessage(xhr.responseText)))
    }

    xhr.onerror = () => {
      reject(
        new LokSunoApiError(
          0,
          'Unable to reach the LokSuno server. Please verify the API service is running.',
        ),
      )
    }

    xhr.onabort = () => {
      reject(new LokSunoApiError(0, 'Evidence upload was interrupted before completion.'))
    }

    xhr.send(formData)
  })
}

export async function uploadGrievanceEvidence(
  grievanceId: string,
  file: File,
  onProgress?: (percent: number) => void,
): Promise<GrievanceAttachmentItem> {
  return uploadMultipartWithProgress<GrievanceAttachmentItem>(
    `/api/v1/grievances/${encodeURIComponent(grievanceId)}/evidence`,
    file,
    onProgress,
  )
}

export async function requestEvidenceSignedUrl(
  grievanceId: string,
  attachmentId: string,
): Promise<EvidenceSignedUrlResponse> {
  return apiRequest<EvidenceSignedUrlResponse>(
    `/api/v1/grievances/${encodeURIComponent(grievanceId)}/evidence/${encodeURIComponent(attachmentId)}/signed-url`,
    { method: 'POST' },
  )
}

export async function fetchOfficerWorkQueue(
  filters: OfficerQueueFilters = {},
): Promise<OfficerWorkQueueResponse> {
  const qs = new URLSearchParams()
  if (filters.department_id) qs.set('department_id', filters.department_id)
  if (filters.status) qs.set('status', filters.status)
  if (filters.category) qs.set('category', filters.category)
  if (filters.subcategory) qs.set('subcategory', filters.subcategory)
  if (filters.jurisdiction_id) qs.set('jurisdiction_id', filters.jurisdiction_id)
  if (filters.assigned_officer_id) qs.set('assigned_officer_id', filters.assigned_officer_id)
  if (filters.unassigned) qs.set('unassigned', 'true')
  if (filters.assigned_scope && filters.assigned_scope !== 'all') {
    qs.set('assigned_scope', filters.assigned_scope)
  }
  if (filters.priority) qs.set('priority', filters.priority)
  if (filters.date_from) qs.set('date_from', filters.date_from)
  if (filters.date_to) qs.set('date_to', filters.date_to)
  if (filters.search?.trim()) qs.set('search', filters.search.trim())
  if (filters.sort) qs.set('sort', filters.sort)
  qs.set('limit', String(filters.limit ?? 20))
  qs.set('offset', String(filters.offset ?? 0))

  return apiRequest<OfficerWorkQueueResponse>(`/api/v1/officer/grievances?${qs.toString()}`)
}

export async function fetchOfficerWorkload(
  filters: OfficerWorkloadFilters = {},
): Promise<OfficerWorkloadResponse> {
  const qs = new URLSearchParams()
  if (filters.department_id) qs.set('department_id', filters.department_id)
  if (filters.officer_key) qs.set('officer_key', filters.officer_key)
  if (filters.priority) qs.set('priority', filters.priority)
  if (filters.status) qs.set('status', filters.status)
  if (filters.jurisdiction_id) qs.set('jurisdiction_id', filters.jurisdiction_id)
  if (filters.sla_state && filters.sla_state !== 'all') {
    qs.set('sla_state', filters.sla_state)
  }
  if (filters.date_from) qs.set('date_from', filters.date_from)
  if (filters.date_to) qs.set('date_to', filters.date_to)
  if (filters.sort) qs.set('sort', filters.sort)

  return apiRequest<OfficerWorkloadResponse>(`/api/v1/officer/workload?${qs.toString()}`)
}

export async function fetchDepartmentPerformance(
  filters: DepartmentPerformanceFilters = {},
): Promise<DepartmentPerformanceResponse> {
  const qs = new URLSearchParams()
  if (filters.date_from) qs.set('date_from', filters.date_from)
  if (filters.date_to) qs.set('date_to', filters.date_to)
  if (filters.department_ids) {
    for (const deptId of filters.department_ids) {
      if (deptId) qs.append('department_ids', deptId)
    }
  }
  if (filters.metrics) {
    for (const metric of filters.metrics) {
      if (metric) qs.append('metrics', metric)
    }
  }
  if (filters.category) qs.set('category', filters.category)
  if (filters.jurisdiction_id) qs.set('jurisdiction_id', filters.jurisdiction_id)

  const query = qs.toString()
  return apiRequest<DepartmentPerformanceResponse>(
    query
      ? `/api/v1/officer/analytics/department-performance?${query}`
      : '/api/v1/officer/analytics/department-performance',
  )
}

export async function fetchOfficerWorkloadCalendar(
  filters: OfficerWorkloadCalendarFilters = {},
): Promise<OfficerWorkloadCalendarResponse> {
  const qs = new URLSearchParams()
  if (filters.start_date) qs.set('start_date', filters.start_date)
  if (filters.end_date) qs.set('end_date', filters.end_date)
  if (filters.view) qs.set('view', filters.view)
  if (filters.department_id) qs.set('department_id', filters.department_id)
  if (filters.officer_key) qs.set('officer_key', filters.officer_key)
  if (filters.priority) qs.set('priority', filters.priority)
  if (filters.status) qs.set('status', filters.status)
  if (filters.jurisdiction_id) qs.set('jurisdiction_id', filters.jurisdiction_id)
  if (filters.assigned_scope && filters.assigned_scope !== 'all') {
    qs.set('assigned_scope', filters.assigned_scope)
  }

  const query = qs.toString()
  return apiRequest<OfficerWorkloadCalendarResponse>(
    query ? `/api/v1/officer/workload-calendar?${query}` : '/api/v1/officer/workload-calendar',
  )
}

export async function fetchGrievanceAuditComparison(
  refOrId: string,
  filters: AuditComparisonFilters = {},
): Promise<AuditComparisonResponse> {
  const qs = new URLSearchParams()
  if (filters.event_type) qs.set('event_type', filters.event_type)
  if (filters.actor_type) qs.set('actor_type', filters.actor_type)
  if (filters.field_name) qs.set('field_name', filters.field_name)
  if (filters.date_from) qs.set('date_from', filters.date_from)
  if (filters.date_to) qs.set('date_to', filters.date_to)
  if (filters.limit !== undefined) qs.set('limit', String(filters.limit))
  if (filters.offset !== undefined) qs.set('offset', String(filters.offset))

  const query = qs.toString()
  const encodedRef = encodeURIComponent(refOrId.trim())
  return apiRequest<AuditComparisonResponse>(
    query
      ? `/api/v1/officer/grievances/${encodedRef}/audit-comparison?${query}`
      : `/api/v1/officer/grievances/${encodedRef}/audit-comparison`,
  )
}

export async function fetchOfficerPivotReport(
  filters: PivotFilters = {},
): Promise<PivotReportResponse> {
  const qs = new URLSearchParams()
  if (filters.row_dimension) qs.set('row_dimension', filters.row_dimension)
  if (filters.col_dimension) qs.set('col_dimension', filters.col_dimension)
  if (filters.measure) qs.set('measure', filters.measure)
  if (filters.aggregation) qs.set('aggregation', filters.aggregation)
  if (filters.data_source) qs.set('data_source', filters.data_source)
  if (filters.department_id) qs.set('department_id', filters.department_id)
  if (filters.jurisdiction_id) qs.set('jurisdiction_id', filters.jurisdiction_id)
  if (filters.category) qs.set('category', filters.category)
  if (filters.priority) qs.set('priority', filters.priority)
  if (filters.status) qs.set('status', filters.status)
  if (filters.date_from) qs.set('date_from', filters.date_from)
  if (filters.date_to) qs.set('date_to', filters.date_to)
  const query = qs.toString()
  return apiRequest<PivotReportResponse>(
    query ? `/api/v1/officer/analytics/pivot?${query}` : '/api/v1/officer/analytics/pivot',
  )
}

export async function fetchOfficerPivotDrilldown(params: {
  row_dimension: string
  row_key: string
  col_dimension?: string | null
  col_key?: string | null
  measure: string
  filters?: PivotFilters
  limit?: number
  offset?: number
}): Promise<PivotDrilldownResponse> {
  const qs = new URLSearchParams()
  qs.set('row_dimension', params.row_dimension)
  qs.set('row_key', params.row_key)
  if (params.col_dimension && params.col_key) {
    qs.set('col_dimension', params.col_dimension)
    qs.set('col_key', params.col_key)
  }
  qs.set('measure', params.measure)
  const f = params.filters ?? {}
  if (f.data_source) qs.set('data_source', f.data_source)
  if (f.department_id) qs.set('department_id', f.department_id)
  if (f.jurisdiction_id) qs.set('jurisdiction_id', f.jurisdiction_id)
  if (f.category) qs.set('category', f.category)
  if (f.priority) qs.set('priority', f.priority)
  if (f.status) qs.set('status', f.status)
  if (f.date_from) qs.set('date_from', f.date_from)
  if (f.date_to) qs.set('date_to', f.date_to)
  if (params.limit !== undefined) qs.set('limit', String(params.limit))
  if (params.offset !== undefined) qs.set('offset', String(params.offset))
  return apiRequest<PivotDrilldownResponse>(`/api/v1/officer/analytics/pivot/drilldown?${qs.toString()}`)
}

export async function fetchOfficerTrends(
  filters: TrendsFilters = {},
): Promise<HistoricalTrendsResponse> {
  const qs = new URLSearchParams()
  if (filters.grain) qs.set('grain', filters.grain)
  if (filters.data_source) qs.set('data_source', filters.data_source)
  if (filters.department_id) qs.set('department_id', filters.department_id)
  if (filters.jurisdiction_id) qs.set('jurisdiction_id', filters.jurisdiction_id)
  if (filters.category) qs.set('category', filters.category)
  if (filters.priority) qs.set('priority', filters.priority)
  if (filters.status) qs.set('status', filters.status)
  if (filters.date_from) qs.set('date_from', filters.date_from)
  if (filters.date_to) qs.set('date_to', filters.date_to)
  const q = qs.toString()
  return apiRequest<HistoricalTrendsResponse>(
    q ? `/api/v1/officer/analytics/trends?${q}` : '/api/v1/officer/analytics/trends',
  )
}

export async function fetchDepartmentScorecards(
  filters: ScorecardFilters = {},
): Promise<DepartmentScorecardsResponse> {
  const qs = new URLSearchParams()
  if (filters.department_id) qs.append('department_ids', filters.department_id)
  if (filters.jurisdiction_id) qs.set('jurisdiction_id', filters.jurisdiction_id)
  if (filters.category) qs.set('category', filters.category)
  if (filters.date_from) qs.set('date_from', filters.date_from)
  if (filters.date_to) qs.set('date_to', filters.date_to)
  const q = qs.toString()
  return apiRequest<DepartmentScorecardsResponse>(
    q ? `/api/v1/officer/analytics/scorecards?${q}` : '/api/v1/officer/analytics/scorecards',
  )
}

export async function fetchCitizenCorrectionHistory(
  refOrId: string,
): Promise<CitizenCorrectionHistoryResponse> {
  return apiRequest<CitizenCorrectionHistoryResponse>(
    `/api/v1/grievances/${encodeURIComponent(refOrId.trim())}/correction-history`,
  )
}

export async function submitCitizenCorrectionRequest(
  refOrId: string,
  payload: {
    requested_changes: Record<string, string | null>
    correction_reason: string
    expected_version?: number
  },
): Promise<CorrectionRequestItem> {
  return apiRequest<CorrectionRequestItem>(
    `/api/v1/grievances/${encodeURIComponent(refOrId.trim())}/correction-requests`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export async function cancelCitizenCorrectionRequest(
  refOrId: string,
  requestId: string,
): Promise<CorrectionRequestItem> {
  return apiRequest<CorrectionRequestItem>(
    `/api/v1/grievances/${encodeURIComponent(refOrId.trim())}/correction-requests/${encodeURIComponent(requestId)}/cancel`,
    { method: 'POST' },
  )
}

export async function deleteGrievanceEvidence(
  grievanceId: string,
  attachmentId: string,
): Promise<void> {
  await authorizedFetch(
    `/api/v1/grievances/${encodeURIComponent(grievanceId)}/evidence/${encodeURIComponent(attachmentId)}`,
    { method: 'DELETE' },
  )
}

export async function fetchGrievanceMessages(
  refOrId: string,
  options: { limit?: number; offset?: number } = {},
): Promise<ConversationPageResponse> {
  const qs = new URLSearchParams({
    limit: String(options.limit ?? 20),
    offset: String(options.offset ?? 0),
  })
  return apiRequest<ConversationPageResponse>(
    `/api/v1/grievances/${encodeURIComponent(refOrId)}/messages?${qs.toString()}`,
  )
}

export async function postCitizenGrievanceMessage(
  refOrId: string,
  payload: { message_body: string; message_kind?: CitizenMessageKind },
): Promise<GrievanceMessageItem> {
  return apiRequest<GrievanceMessageItem>(
    `/api/v1/grievances/${encodeURIComponent(refOrId)}/messages`,
    {
      method: 'POST',
      body: JSON.stringify({
        message_body: payload.message_body,
        message_kind: payload.message_kind ?? 'REPLY',
      }),
    },
  )
}

export async function markCitizenMessageRead(
  refOrId: string,
  messageId: string,
): Promise<MarkMessageReadResponse> {
  return apiRequest<MarkMessageReadResponse>(
    `/api/v1/grievances/${encodeURIComponent(refOrId)}/messages/${encodeURIComponent(messageId)}/read`,
    {
      method: 'POST',
    },
  )
}

export async function fetchResolutionFeedbackOverview(
  refOrId: string,
): Promise<ResolutionFeedbackOverviewResponse> {
  return apiRequest<ResolutionFeedbackOverviewResponse>(
    `/api/v1/grievances/${encodeURIComponent(refOrId)}/resolution-feedback`,
  )
}

export async function submitResolutionFeedback(
  refOrId: string,
  payload: {
    rating: number
    resolution_confirmed: boolean
    feedback_comment: string
  },
): Promise<ResolutionFeedbackItem> {
  return apiRequest<ResolutionFeedbackItem>(
    `/api/v1/grievances/${encodeURIComponent(refOrId)}/resolution-feedback`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export async function submitResolutionDispute(
  refOrId: string,
  payload: {
    dispute_reason: string
    supporting_explanation?: string | null
    resolution_attempt_id?: string | null
    evidence_ids?: string[]
  },
): Promise<GrievanceDisputeItem> {
  return apiRequest<GrievanceDisputeItem>(
    `/api/v1/grievances/${encodeURIComponent(refOrId)}/disputes`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export async function fetchCitizenResolutionEvidence(
  refOrId: string,
): Promise<CitizenResolutionViewResponse> {
  return apiRequest<CitizenResolutionViewResponse>(
    `/api/v1/grievances/${encodeURIComponent(refOrId)}/resolution-evidence`,
  )
}

export async function stageCitizenDisputeEvidence(
  refOrId: string,
  file: File,
  onProgress?: (percent: number) => void,
): Promise<LifecycleEvidenceItem> {
  return uploadMultipartWithProgress<LifecycleEvidenceItem>(
    `/api/v1/grievances/${encodeURIComponent(refOrId)}/disputes/evidence`,
    file,
    onProgress,
  )
}

export async function deleteStagedCitizenDisputeEvidence(
  refOrId: string,
  evidenceId: string,
): Promise<void> {
  await authorizedFetch(
    `/api/v1/grievances/${encodeURIComponent(refOrId)}/disputes/evidence/${encodeURIComponent(evidenceId)}`,
    { method: 'DELETE' },
  )
}

export async function requestCitizenLifecycleSignedUrl(
  refOrId: string,
  evidenceId: string,
): Promise<LifecycleSignedUrlResponse> {
  return apiRequest<LifecycleSignedUrlResponse>(
    `/api/v1/grievances/${encodeURIComponent(refOrId)}/lifecycle-evidence/${encodeURIComponent(evidenceId)}/signed-url`,
    { method: 'POST' },
  )
}

export async function fetchCitizenMapLayers(): Promise<CitizenMapLayersResponse> {
  return apiRequest<CitizenMapLayersResponse>('/api/v1/map/layers')
}

export async function fetchCitizenHeatmap(options?: {
  categoryId?: string | null
  zoom?: number
}): Promise<CitizenHeatmapResponse> {
  const params = new URLSearchParams()
  if (options?.categoryId) {
    params.set('category_id', options.categoryId)
  }
  if (typeof options?.zoom === 'number' && Number.isFinite(options.zoom)) {
    params.set('zoom', String(Math.round(options.zoom)))
  }
  const qs = params.toString()
  return apiRequest<CitizenHeatmapResponse>(`/api/v1/map/heatmap${qs ? `?${qs}` : ''}`)
}

export async function fetchCitizenGrievancesByRadius(options: {
  latitude: number
  longitude: number
  radiusMetres: RadiusPresetMetres
  page?: number
  pageSize?: number
}): Promise<RadiusSearchResponse> {
  const params = new URLSearchParams({
    latitude: options.latitude.toFixed(6),
    longitude: options.longitude.toFixed(6),
    radius_metres: String(options.radiusMetres),
    page: String(options.page ?? 1),
    page_size: String(options.pageSize ?? 10),
  })
  return apiRequest<RadiusSearchResponse>(`/api/v1/map/radius-search?${params.toString()}`)
}

export async function fetchCitizenGrievancesByArea(options: {
  geometry: GeoJsonPolygonGeometry
  shapeKind: AreaShapeKind
  page?: number
  pageSize?: number
}): Promise<AreaSearchResponse> {
  return apiRequest<AreaSearchResponse>('/api/v1/map/area-search', {
    method: 'POST',
    body: JSON.stringify({
      geometry: options.geometry,
      shape_kind: options.shapeKind,
      page: options.page ?? 1,
      page_size: options.pageSize ?? 10,
    }),
  })
}

export async function forwardGeocodeAddress(options: {
  query: string
  language: LanguageCode
  limit?: number
}): Promise<ForwardGeocodeResponse> {
  const params = new URLSearchParams({
    q: options.query,
    language: options.language,
    limit: String(options.limit ?? 5),
  })
  return apiRequest<ForwardGeocodeResponse>(`/api/v1/geocoding/search?${params.toString()}`)
}

export async function reverseGeocodeCoordinates(options: {
  latitude: number
  longitude: number
  language: LanguageCode
}): Promise<ReverseGeocodeResponse> {
  const params = new URLSearchParams({
    latitude: options.latitude.toFixed(6),
    longitude: options.longitude.toFixed(6),
    language: options.language,
  })
  return apiRequest<ReverseGeocodeResponse>(`/api/v1/geocoding/reverse?${params.toString()}`)
}

export async function fetchDepartmentsCatalog(): Promise<DepartmentCatalogItem[]> {
  return apiRequest<DepartmentCatalogItem[]>('/api/v1/catalog/departments')
}

export async function fetchDepartmentServiceAreas(options: {
  departmentId: string
  jurisdictionId?: string | null
}): Promise<DepartmentServiceAreasResponse> {
  const params = new URLSearchParams()
  params.set('department_id', options.departmentId)
  if (options.jurisdictionId) {
    params.set('jurisdiction_id', options.jurisdictionId)
  }
  return apiRequest<DepartmentServiceAreasResponse>(`/api/v1/map/service-areas?${params.toString()}`)
}

export async function fetchTemporalGeoViews(options: {
  grain: TimeGrain
  dataSource: TemporalDataSource
  dateFrom: string
  dateTo: string
  departmentId?: string | null
  jurisdictionId?: string | null
  activePeriod?: string | null
  comparePeriod?: string | null
}): Promise<TemporalGeoViewResponse> {
  const params = new URLSearchParams()
  params.set('grain', options.grain)
  params.set('data_source', options.dataSource)
  params.set('date_from', options.dateFrom)
  params.set('date_to', options.dateTo)
  if (options.departmentId) params.set('department_id', options.departmentId)
  if (options.jurisdictionId) params.set('jurisdiction_id', options.jurisdictionId)
  if (options.activePeriod) params.set('active_period', options.activePeriod)
  if (options.comparePeriod) params.set('compare_period', options.comparePeriod)
  return apiRequest<TemporalGeoViewResponse>(`/api/v1/map/temporal-views?${params.toString()}`)
}

export async function fetchOfficerCorrectionRequests(
  statusFilter = '',
): Promise<OfficerCorrectionQueueResponse> {
  const qs = new URLSearchParams()
  if (statusFilter) qs.set('status', statusFilter)
  const query = qs.toString()
  return apiRequest<OfficerCorrectionQueueResponse>(
    query ? `/api/v1/officer/correction-requests?${query}` : '/api/v1/officer/correction-requests',
  )
}

export async function decideOfficerCorrectionRequest(
  requestId: string,
  approve: boolean,
  decisionReason: string,
): Promise<CorrectionRequestItem> {
  const action = approve ? 'approve' : 'reject'
  return apiRequest<CorrectionRequestItem>(
    `/api/v1/officer/correction-requests/${encodeURIComponent(requestId)}/${action}`,
    {
      method: 'POST',
      body: JSON.stringify({ decision_reason: decisionReason }),
    },
  )
}

export async function fetchOfficerGrievanceDetail(
  refOrId: string,
  actorUserId?: string,
): Promise<OfficerQueueCaseCardItem> {
  const payload = await apiRequest<{
    id: string
    tracking_ref: string
    title: string
    description: string
    category_id: string
    category_name: string
    subcategory: string | null
    department_id: string | null
    department_name: string | null
    jurisdiction_id: string | null
    taluka_name: string | null
    locality: string
    canonical_status: string
    status_label: string
    priority: string | null
    sla_due_at: string | null
    assigned_officer_id: string | null
    is_sensitive: boolean
    created_at: string
    updated_at: string
  }>(`/api/v1/officer/grievances/${encodeURIComponent(refOrId)}`)

  return {
    id: payload.id,
    tracking_ref: payload.tracking_ref,
    title: payload.title,
    public_summary: payload.description,
    category_id: payload.category_id,
    category_name: payload.category_name,
    subcategory: payload.subcategory ?? '',
    department_id: payload.department_id ?? '',
    department_name: payload.department_name ?? '',
    jurisdiction_id: payload.jurisdiction_id,
    taluka_name: payload.taluka_name ?? '',
    locality: payload.locality ?? '',
    canonical_status: payload.canonical_status,
    status_label: payload.status_label,
    priority: (payload.priority as OfficerQueueCaseCardItem['priority']) ?? null,
    sla_due_at: payload.sla_due_at,
    assigned_officer_id: payload.assigned_officer_id,
    is_assigned_to_me: Boolean(actorUserId && payload.assigned_officer_id === actorUserId),
    is_sensitive: Boolean(payload.is_sensitive),
    created_at: payload.created_at,
    updated_at: payload.updated_at,
  }
}

export async function checkIsActiveOfficer(): Promise<boolean> {
  try {
    const resp = await authorizedFetch('/api/v1/role')
    const data = (await resp.json()) as { is_officer?: boolean }
    return Boolean(data.is_officer)
  } catch (err) {
    if (err instanceof LokSunoApiError && (err.status === 403 || err.status === 404)) {
      return false
    }
    throw err
  }
}

export async function fetchGrievanceOutstandingWork(
  refOrId: string,
): Promise<CitizenOutstandingWorkResponse> {
  return apiRequest<CitizenOutstandingWorkResponse>(
    `/api/v1/grievances/${encodeURIComponent(refOrId)}/outstanding-work`,
  )
}
