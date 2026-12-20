import type { GrievanceLocationSubmission } from '../features/location/location-types'

export type LanguageCode = 'en' | 'hi' | 'mr'

export type IncidentDurationCode =
  | 'today_new'
  | 'days_1_7'
  | 'weeks_1_4'
  | 'months_1_6'
  | 'months_6_plus'
  | 'ongoing'
  | 'unknown'

export type PortalRoute =
  | 'dashboard'
  | 'new_grievance'
  | 'my_grievances'
  | 'grievance_detail'
  | 'profile'
  | 'assistant'
  | 'citizen_map'

export type GrievanceFilterGroup =
  | 'all'
  | 'under_review'
  | 'in_progress'
  | 'resolved'
  | 'closed'

export type PriorityLevel = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW'

export interface CitizenProfile {
  id: string
  email: string | null
  display_name: string | null
  preferred_language: LanguageCode
  profile_complete: boolean
  account_role: 'citizen'
  contact_phone?: string | null
  home_jurisdiction_id?: string | null
  home_taluka_name?: string | null
  home_locality?: string | null
  home_postal_code?: string | null
  home_district_name?: string
  home_state_name?: string
  created_at?: string | null
  updated_at?: string | null
}

export interface UpdateCitizenProfilePayload {
  display_name: string
  preferred_language: LanguageCode
  contact_phone?: string | null
  home_jurisdiction_id?: string | null
  home_locality?: string | null
  home_postal_code?: string | null
}

export interface CategoryMasterItem {
  category_id: string
  category_name: string
  subcategory: string
  responsible_department_id: string
  responsible_department_code: string
  responsible_department_name: string
  sla_days: number
  default_priority: PriorityLevel
  sensitive: boolean
  identity_hiding: boolean
}

export interface JurisdictionItem {
  id: string
  jurisdiction_code: string
  name: string
  jurisdiction_level: string
}

export interface CreateGrievancePayload {
  title: string
  category_id: string
  subcategory: string
  description: string
  jurisdiction_id: string
  locality: string
  location?: GrievanceLocationSubmission | null
  incident_date?: string | null
  incident_duration?: IncidentDurationCode | null
  reference_number?: string | null
  desired_outcome?: string | null
}

export interface GrievanceLocationDetail {
  location_source: 'BROWSER_GPS_CONFIRMED' | 'LOCALITY_FALLBACK' | 'UNKNOWN'
  latitude?: number | null
  longitude?: number | null
  accuracy_metres?: number | null
  captured_at?: string | null
  confirmed_by_citizen_at?: string | null
}

export interface GrievanceSummaryCounts {
  total: number
  under_review: number
  in_progress: number
  resolved: number
  closed: number
}

export interface GrievanceListItem {
  id: string
  tracking_ref: string
  title: string
  category_id: string
  category_name: string
  subcategory: string
  department_name: string
  taluka_name: string
  locality: string
  canonical_status: string
  status_label: string
  status_group: 'under_review' | 'in_progress' | 'resolved' | 'closed'
  is_sensitive: boolean
  sla_days: number
  sla_due_at: string | null
  created_at: string
  updated_at: string
}

export interface GrievanceListResponse {
  counts: GrievanceSummaryCounts
  items: GrievanceListItem[]
}

export interface GrievanceStatusHistoryItem {
  id: string
  from_status: string | null
  to_status: string
  to_status_label: string
  actor_kind: string
  reason_code: string
  safe_note: string | null
  created_at: string
}

export interface GrievanceAttachmentItem {
  id: string
  grievance_id: string
  original_filename: string
  verified_mime_type: string
  file_size_bytes: number
  sha256: string
  scan_status: 'QUARANTINED' | 'CLEAN' | 'REJECTED' | 'SCAN_UNAVAILABLE'
  visibility: 'OWNER_ONLY' | 'CASE_RESTRICTED'
  exif_stripped: boolean
  created_at: string
}

export interface EvidenceSignedUrlResponse {
  attachment_id: string
  signed_url: string
  expires_in_seconds: number
  filename: string
  verified_mime_type: string
}

export interface GrievanceDetail {
  id: string
  tracking_ref: string
  title: string
  description: string
  category_id: string
  category_name: string
  subcategory: string
  department_name: string
  taluka_name: string
  locality: string
  canonical_status: string
  status_label: string
  priority: PriorityLevel
  is_sensitive: boolean
  identity_hiding: boolean
  sla_days: number
  sla_due_at: string | null
  created_at: string
  updated_at: string
  status_history: GrievanceStatusHistoryItem[]
  attachments?: GrievanceAttachmentItem[]
  location?: GrievanceLocationDetail | null
  incident_date?: string | null
  incident_duration?: IncidentDurationCode | null
  reference_number?: string | null
  desired_outcome?: string | null
}

export type MessageSenderType = 'CITIZEN' | 'DEPARTMENT_OFFICER' | 'SYSTEM'
export type CitizenMessageKind = 'REPLY' | 'CLARIFICATION'
export type DepartmentMessageKind = 'REPLY' | 'INFO_REQUEST' | 'CLARIFICATION'
export type GrievanceMessageKind = 'REPLY' | 'INFO_REQUEST' | 'CLARIFICATION' | 'STATUS_NOTE'

export interface GrievanceMessageItem {
  id: string
  grievance_id: string
  sender_type: MessageSenderType
  message_kind: GrievanceMessageKind
  sender_label: string
  message_body: string
  read_by_citizen_at: string | null
  read_by_department_at: string | null
  created_at: string
}

export interface ConversationPageResponse {
  grievance_id: string
  tracking_ref: string
  total_count: number
  unread_for_citizen_count: number
  unread_for_department_count: number
  limit: number
  offset: number
  has_more: boolean
  items: GrievanceMessageItem[]
}

export interface MarkMessageReadResponse {
  message_id: string
  grievance_id: string
  read_by_citizen_at: string | null
  read_by_department_at: string | null
}

export type DisputeReviewStatus =
  | 'PENDING'
  | 'UNDER_REVIEW'
  | 'ACCEPTED_REOPENED'
  | 'REJECTED'

export type O3IntegrationStatus = 'PENDING_O3_ENGINE' | 'CONNECTED'

export interface ResolutionFeedbackItem {
  id: string
  grievance_id: string
  grievance_status_at_submission: string
  rating: number
  resolution_confirmed: boolean
  feedback_comment: string
  created_at: string
}

export interface LifecycleEvidenceItem {
  id: string
  grievance_id: string
  evidence_purpose: 'RESOLUTION_EVIDENCE' | 'DISPUTE_EVIDENCE'
  resolution_attempt_id?: string | null
  dispute_id?: string | null
  uploaded_by: string
  actor_role: 'officer' | 'supervisor' | 'admin' | 'citizen'
  original_filename: string
  verified_mime_type: string
  media_kind: 'image' | 'document' | 'video'
  file_size_bytes: number
  sha256: string
  exif_stripped: boolean
  metadata_sanitized: boolean
  image_width?: number | null
  image_height?: number | null
  visibility:
    | 'STAFF_ONLY_STAGED'
    | 'STAFF_REVIEW_ONLY'
    | 'CITIZEN_OWNER_STAGED'
    | 'CASE_PARTICIPANTS'
  upload_state: 'STAGED' | 'FINALIZED' | 'ABANDONED' | 'CLEANED_UP'
  created_at: string
  finalized_at?: string | null
}

export interface VideoCapabilityStatus {
  enabled: boolean
  max_file_size_mb: number
  max_duration_seconds: number
  allowed_mime_types: string[]
  gated_reason?: string | null
}

export interface LifecycleEvidenceCapabilities {
  max_resolution_files_per_attempt: number
  max_dispute_files_per_dispute: number
  max_image_file_size_mb: number
  max_image_dimension_px: number
  allowed_resolution_mime_types: string[]
  allowed_dispute_mime_types: string[]
  video: VideoCapabilityStatus
}

export interface ResolutionAttemptSummary {
  id: string
  grievance_id: string
  attempt_number: number
  submitted_by_user_id: string
  resolution_note: string
  target_status?: 'RESOLUTION_PENDING_REVIEW' | 'RESOLVED' | null
  status_history_id?: string | null
  review_outcome:
    | 'PENDING'
    | 'SUBMITTED'
    | 'APPROVED'
    | 'RETURNED'
    | 'CLOSED'
    | 'DISPUTED'
    | 'REOPENED'
    | 'SUPERSEDED'
    | 'ABANDONED'
  is_citizen_visible: boolean
  review_note?: string | null
  created_at: string
  finalized_at?: string | null
  reviewed_at?: string | null
  evidence: LifecycleEvidenceItem[]
}

export interface CitizenResolutionViewResponse {
  grievance_id: string
  tracking_ref: string
  canonical_status: string
  capabilities: LifecycleEvidenceCapabilities
  attempts: ResolutionAttemptSummary[]
  staged_dispute_evidence: LifecycleEvidenceItem[]
  finalized_dispute_evidence: LifecycleEvidenceItem[]
}

export interface OfficerResolutionContextResponse {
  grievance_id: string
  tracking_ref: string
  canonical_status: string
  version: number
  capabilities: LifecycleEvidenceCapabilities
  active_attempt: ResolutionAttemptSummary | null
  attempts: ResolutionAttemptSummary[]
  dispute_evidence: LifecycleEvidenceItem[]
}

export interface LifecycleSignedUrlResponse {
  evidence_id: string
  signed_url: string
  expires_in_seconds: number
  filename: string
  verified_mime_type: string
}

export interface GrievanceDisputeItem {
  id: string
  grievance_id: string
  tracking_ref: string
  dispute_reason: string
  supporting_explanation: string | null
  grievance_status_at_dispute: string
  review_status: DisputeReviewStatus
  related_status_history_id: string | null
  review_decision_note: string | null
  reviewed_at: string | null
  created_at: string
  o3_transition_applied: boolean
  resolution_attempt_id?: string | null
  evidence_items?: LifecycleEvidenceItem[]
}

export interface ResolutionFeedbackOverviewResponse {
  grievance_id: string
  tracking_ref: string
  canonical_status: string
  eligible_for_feedback: boolean
  eligible_for_dispute: boolean
  feedback: ResolutionFeedbackItem | null
  disputes: GrievanceDisputeItem[]
  has_active_dispute: boolean
  o3_integration_status: O3IntegrationStatus
}

export interface MapGrievanceMarkerItem {
  id: string
  tracking_ref: string
  title: string
  category_id: string
  category_name: string
  canonical_status: string
  status_label: string
  latitude: number
  longitude: number
  accuracy_metres: number | null
  created_at: string
}

export interface MapBoundaryFeatureItem {
  id: string
  code: string
  name: string
  geometry: {
    type: string
    coordinates: unknown
  }
}

export interface MapLayerAvailabilityItem {
  id:
    | 'my_submitted_grievances'
    | 'grievance_clusters'
    | 'grievance_heatmap'
    | 'shared_grievance_heatmap'
    | 'taluka_boundaries'
    | 'department_service_areas'
  available: boolean
  unavailable_reason: string | null
  feature_count: number
}

export interface CitizenMapLayersResponse {
  layers: MapLayerAvailabilityItem[]
  my_grievances: MapGrievanceMarkerItem[]
  taluka_boundaries: MapBoundaryFeatureItem[]
  department_service_areas: MapBoundaryFeatureItem[]
}

export interface HeatmapCellItem {
  cell_lat: number
  cell_lng: number
  count: number
  intensity: number
}

export interface CitizenHeatmapResponse {
  available: boolean
  unavailable_reason: string | null
  scope: 'citizen_own' | 'cross_citizen_restricted'
  grid_size_deg: number
  min_cell_threshold: number
  total_eligible_records: number
  suppressed_records: number
  max_cell_count: number
  cells: HeatmapCellItem[]
  shared_heatmap_available: boolean
  shared_heatmap_unavailable_reason: string
}

export const RADIUS_SEARCH_PRESETS = [250, 500, 1000, 2000, 5000] as const
export type RadiusPresetMetres = (typeof RADIUS_SEARCH_PRESETS)[number]

export interface RadiusSearchGrievanceItem {
  id: string
  tracking_ref: string
  title: string
  category_id: string
  category_name: string
  subcategory: string
  canonical_status: string
  status_label: string
  created_at: string
  distance_metres: number
  latitude: number
  longitude: number
}

export interface RadiusSearchResponse {
  center_lat: number
  center_lng: number
  radius_metres: number
  total_count: number
  page: number
  page_size: number
  has_more: boolean
  items: RadiusSearchGrievanceItem[]
}

export type AreaShapeKind = 'polygon' | 'rectangle'

export interface GeoJsonPolygonGeometry {
  type: 'Polygon'
  coordinates: [number, number][][]
}

export interface AreaSearchGrievanceItem {
  id: string
  tracking_ref: string
  title: string
  category_id: string
  category_name: string
  subcategory: string
  canonical_status: string
  status_label: string
  created_at: string
  latitude: number
  longitude: number
}

export interface AreaSearchResponse {
  shape_kind: AreaShapeKind
  vertex_count: number
  area_sq_km: number
  total_count: number
  page: number
  page_size: number
  has_more: boolean
  items: AreaSearchGrievanceItem[]
}

export interface GeocodingResultItem {
  provider: string
  display_address: string
  locality_hint: string | null
  latitude: number
  longitude: number
  bounding_box: number[] | null
  place_type: string | null
  importance: number | null
}

export interface ForwardGeocodeResponse {
  provider: string
  query: string
  cached: boolean
  results: GeocodingResultItem[]
}

export interface ReverseGeocodeResponse {
  provider: string
  latitude: number
  longitude: number
  cached: boolean
  found: boolean
  result: GeocodingResultItem | null
  disclaimer: string
}

export type ServiceAreaAvailabilityStatus =
  | 'VERIFIED_AVAILABLE'
  | 'UNAVAILABLE_SYNTHETIC_UNIFORM_MAPPING'
  | 'UNAVAILABLE_MISSING_POLYGON'
  | 'UNAVAILABLE_NO_COVERAGE'

export type ServiceAreaVerificationStatus =
  | 'VERIFIED'
  | 'UNVERIFIED_SYNTHETIC_UNIFORM'
  | 'UNAVAILABLE'

export interface DepartmentCatalogItem {
  id: string
  source_department_id: string
  department_name: string
  service_scope: string
  jurisdiction_type: string
}

export interface ServiceAreaProvenance {
  source_label: string
  is_authoritative: boolean
  is_synthetic_uniform_mapping: boolean
  osm_reference_only_disclaimer: string
  notes: string
}

export interface DepartmentServiceAreaFeature {
  id: string
  department_id: string
  department_name: string
  jurisdiction_id: string
  jurisdiction_code: string
  jurisdiction_name: string
  jurisdiction_level: string
  coverage_source: string
  verification_status: ServiceAreaVerificationStatus
  verified_at: string | null
  highlighted: boolean
  geometry: Record<string, unknown>
}

export interface ServiceAreaLegendItem {
  id: string
  label: string
  color: string
  style: 'solid' | 'dashed' | 'muted'
}

export interface DepartmentServiceAreasResponse {
  department: DepartmentCatalogItem
  jurisdiction_id: string | null
  coverage_available: boolean
  availability_status: ServiceAreaAvailabilityStatus
  verification_status: ServiceAreaVerificationStatus
  unavailable_reason: string | null
  source_provenance: ServiceAreaProvenance
  features: DepartmentServiceAreaFeature[]
  legend: ServiceAreaLegendItem[]
}

export type TimeGrain = 'daily' | 'weekly' | 'monthly'
export type TemporalDataSource = 'LIVE_OPERATIONAL' | 'SYNTHETIC_DEMO'

export interface TemporalProvenance {
  data_source: TemporalDataSource
  source_label: string
  is_synthetic: boolean
  timezone: string
  aggregation_level: string
  k_suppression_threshold: number
  boundary_disclaimer: string
}

export interface TemporalPeriodBucket {
  period_start: string
  period_label: string
  total_count: number | null
  suppressed: boolean
  jurisdiction_count: number
}

export interface TemporalJurisdictionAggregate {
  period_start: string
  jurisdiction_id: string
  jurisdiction_code: string
  jurisdiction_name: string
  jurisdiction_level: string
  count: number | null
  suppressed: boolean
  intensity: number
  boundary_available: boolean
  geometry: Record<string, unknown> | null
}

export interface MissingBoundaryJurisdiction {
  jurisdiction_id: string
  jurisdiction_code: string
  jurisdiction_name: string
  jurisdiction_level: string
  reason: string
}

export interface TemporalComparisonSummary {
  active_period: string
  compare_period: string
  active_total: number | null
  compare_total: number | null
  delta: number | null
  suppressed: boolean
}

export interface TemporalLegendBucket {
  id: string
  label: string
  color: string
  min_intensity: number
  max_intensity: number
}

export interface TemporalGeoViewResponse {
  grain: TimeGrain
  data_source: TemporalDataSource
  date_from: string
  date_to: string
  department_id: string | null
  jurisdiction_id: string | null
  active_period: string | null
  compare_period: string | null
  periods: TemporalPeriodBucket[]
  jurisdiction_aggregates: TemporalJurisdictionAggregate[]
  missing_boundary_jurisdictions: MissingBoundaryJurisdiction[]
  comparison_summary: TemporalComparisonSummary | null
  legend: TemporalLegendBucket[]
  source_provenance: TemporalProvenance
}

export type CorrectionRequestStatus = 'PENDING' | 'APPROVED' | 'REJECTED' | 'CANCELLED'

export interface CorrectionFieldChange {
  field_name: string
  field_label: string
  previous_value: string | null
  requested_value: string | null
}

export interface OriginalSubmissionSnapshot {
  grievance_id: string
  original_title: string
  original_public_summary: string
  original_category_id: string
  original_jurisdiction_id: string | null
  original_broad_taluka: string | null
  original_broad_locality: string | null
  original_submitted_at: string
}

export interface CorrectionRequestItem {
  id: string
  grievance_id: string
  tracking_ref: string
  status: CorrectionRequestStatus
  correction_reason: string
  changes: CorrectionFieldChange[]
  grievance_version_at_request: number
  reviewer_label: string | null
  reviewed_at: string | null
  decision_reason: string | null
  applied_at: string | null
  p1_audit_event_id: string | null
  created_at: string
  updated_at: string
}

export interface CitizenCorrectionHistoryResponse {
  grievance_id: string
  tracking_ref: string
  current_version: number
  original_submission: OriginalSubmissionSnapshot
  current_values: Record<string, string | null>
  requests: CorrectionRequestItem[]
  p1_audit_writer_available: boolean
  p1_unavailable_reason: string | null
}

export interface OfficerCorrectionQueueResponse {
  requests: CorrectionRequestItem[]
  total: number
  p1_audit_writer_available: boolean
  p1_unavailable_reason: string | null
}

export interface CitizenOutstandingWorkItem {
  item_id: string
  department_name: string
  work_summary: string
  status: 'pending' | 'in_progress' | 'awaiting_review' | 'completed' | 'blocked'
  priority?: string | null
  updated_at?: string | null
}

export interface CitizenDepartmentHandoffItem {
  department_name: string
  status_label: string
  canonical_status: string
  changed_at: string
}

export interface CitizenOutstandingWorkResponse {
  grievance_id: string
  tracking_ref: string
  current_status: string
  status_label: string
  current_department_name: string
  ownership_status:
    | 'assigned'
    | 'pending_assignment'
    | 'resolved_pending_confirmation'
    | 'disputed_under_review'
    | 'closed'
  closure_disputable: boolean
  resolution_evidence_count: number
  dispute_evidence_count: number
  open_disputes_count: number
  outstanding_items: CitizenOutstandingWorkItem[]
  department_handoffs: CitizenDepartmentHandoffItem[]
  summary_message: string
}
