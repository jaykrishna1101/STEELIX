import type {
  CategoryMasterItem,
  JurisdictionItem,
  PriorityLevel,
} from './citizen'

export type QueueSortOption =
  | 'newest'
  | 'oldest'
  | 'recently_updated'
  | 'priority_oldest'
  | 'priority_newest'
  | 'priority_recently_updated'
  | 'priority_sla_due'
export type AssignmentFilterScope = 'all' | 'assigned_to_me' | 'unassigned'

export interface PriorityCountsSummary {
  critical: number
  high: number
  medium: number
  low: number
  unspecified: number
  total: number
}

export interface StaffScopeDepartment {
  department_id: string
  department_code: string
  department_name: string
  role: string
  jurisdiction_id: string | null
  jurisdiction_name: string | null
}

export interface OfficerQueueCaseCardItem {
  id: string
  tracking_ref: string
  title: string
  public_summary: string
  category_id: string
  category_name: string
  subcategory: string
  department_id: string
  department_name: string
  jurisdiction_id: string | null
  taluka_name: string
  locality: string
  canonical_status: string
  status_label: string
  priority: PriorityLevel | null
  sla_due_at: string | null
  assigned_officer_id: string | null
  is_assigned_to_me: boolean
  is_sensitive: boolean
  created_at: string
  updated_at: string
}

export interface OfficerQueueFilters {
  department_id?: string
  status?: string
  category?: string
  subcategory?: string
  jurisdiction_id?: string
  assigned_officer_id?: string
  unassigned?: boolean
  assigned_scope?: AssignmentFilterScope
  priority?: PriorityLevel | ''
  date_from?: string
  date_to?: string
  search?: string
  sort?: QueueSortOption
  limit?: number
  offset?: number
}

export interface OfficerQueueFilterOptions {
  statuses: string[]
  priorities: PriorityLevel[]
  departments: StaffScopeDepartment[]
  categories: CategoryMasterItem[]
  jurisdictions: JurisdictionItem[]
}

export interface OfficerWorkQueueResponse {
  actor_user_id: string
  staff_roles: string[]
  permitted_departments: StaffScopeDepartment[]
  total_count: number
  priority_counts?: PriorityCountsSummary
  limit: number
  offset: number
  has_more: boolean
  applied_filters: {
    department_id: string | null
    status: string | null
    category: string | null
    subcategory: string | null
    jurisdiction_id: string | null
    assigned_officer_id: string | null
    unassigned: boolean
    assigned_scope: AssignmentFilterScope
    priority: PriorityLevel | null
    date_from: string | null
    date_to: string | null
    search: string | null
    sort: QueueSortOption
  }
  filter_options: OfficerQueueFilterOptions
  items: OfficerQueueCaseCardItem[]
}

export type WorkloadSortOption =
  | 'highest_workload'
  | 'lowest_workload'
  | 'most_critical'
  | 'most_overdue'
  | 'officer_label'

export type SlaStateFilter = 'all' | 'overdue' | 'on_track' | 'no_sla'

export interface DepartmentWorkloadSummary {
  total_grievances: number
  assigned_grievances: number
  unassigned_grievances: number
  active_grievances: number
  resolved_grievances: number
  overdue_grievances: number
  on_track_grievances: number
  missing_sla_grievances: number
}

export interface OfficerWorkloadBucket {
  officer_key: string
  display_label: string
  is_current_actor: boolean
  directory_available: boolean
  assigned_total: number
  active_assigned: number
  resolved_assigned: number
  critical_count: number
  high_count: number
  medium_count: number
  low_count: number
  unspecified_priority_count: number
  overdue_count: number
  share_of_total_percent: number
}

export interface UnassignedWorkloadSummary {
  total_unassigned: number
  active_unassigned: number
  resolved_unassigned: number
  priority_breakdown: PriorityCountsSummary
  status_breakdown: Record<string, number>
}

export interface SlaBreakdownSummary {
  overdue_active: number
  on_track_active: number
  missing_sla_active: number
  resolved_or_closed: number
}

export interface OfficerFilterOption {
  officer_key: string
  display_label: string
  is_current_actor: boolean
}

export interface WorkloadDataAvailability {
  has_active_staff_assignments: boolean
  staff_directory_available: boolean
  sla_data_present: boolean
  note: string
}

export interface OfficerWorkloadFilters {
  department_id?: string
  officer_key?: string
  priority?: PriorityLevel | ''
  status?: string
  jurisdiction_id?: string
  sla_state?: SlaStateFilter
  date_from?: string
  date_to?: string
  sort?: WorkloadSortOption
}

export interface OfficerWorkloadResponse {
  actor_user_id: string
  staff_roles: string[]
  permitted_departments: StaffScopeDepartment[]
  department_summary: DepartmentWorkloadSummary
  officer_workloads: OfficerWorkloadBucket[]
  unassigned_workload: UnassignedWorkloadSummary
  priority_breakdown: PriorityCountsSummary
  status_breakdown: Record<string, number>
  sla_breakdown: SlaBreakdownSummary
  applied_filters: {
    department_id: string | null
    officer_id: string | null
    officer_key: string | null
    priority: PriorityLevel | null
    status: string | null
    jurisdiction_id: string | null
    sla_state: SlaStateFilter
    date_from: string | null
    date_to: string | null
    sort: WorkloadSortOption
  }
  filter_options: OfficerQueueFilterOptions
  officer_filter_options: OfficerFilterOption[]
  metric_definitions: Record<string, string>
  data_availability: WorkloadDataAvailability
}

export type PerformanceMetricId =
  | 'total_intake'
  | 'active_backlog'
  | 'unassigned_backlog'
  | 'resolved_or_closed_count'
  | 'resolution_rate_pct'
  | 'median_resolution_hours'
  | 'avg_resolution_hours'
  | 'p90_resolution_hours'
  | 'sla_compliance_rate_pct'

export type PerformanceSortOption =
  | 'department_name'
  | 'total_intake'
  | 'active_backlog'
  | 'resolution_rate_pct'
  | 'median_resolution_hours'

export interface SuppressedCountBucket {
  key: string
  label: string
  count: number | null
  suppressed: boolean
}

export interface SlaMetricSlot {
  metric_id: string
  label: string
  status: 'unavailable' | 'available'
  value: number | null
  reason: string
  dependency: string
}

export interface DataQualitySummary {
  missing_resolved_timestamp_count: number
  invalid_timestamp_count: number
  missing_jurisdiction_count: number
  reopened_count: number
  p90_sample_size: number
  warnings: string[]
}

export interface DepartmentPerformanceMetrics {
  department_id: string
  department_code: string
  department_name: string
  data_provenance: 'LIVE_OPERATIONAL'
  total_intake: number
  active_backlog: number
  assigned_active_count: number
  unassigned_backlog: number
  resolved_only_count: number
  closed_count: number
  resolved_or_closed_count: number
  reopened_count: number
  resolution_rate_pct: number | null
  avg_resolution_hours: number | null
  median_resolution_hours: number | null
  p90_resolution_hours: number | null
  overdue_timestamp_count: number
  priority_backlog: PriorityCountsSummary
  category_distribution: SuppressedCountBucket[]
  jurisdiction_backlog: SuppressedCountBucket[]
  sla_compliance: SlaMetricSlot
  sla_breach_count: SlaMetricSlot
  data_quality: DataQualitySummary
}

export interface DepartmentPerformanceSummary {
  data_provenance: 'LIVE_OPERATIONAL'
  total_intake: number
  active_backlog: number
  assigned_active_count: number
  unassigned_backlog: number
  resolved_only_count: number
  closed_count: number
  resolved_or_closed_count: number
  reopened_count: number
  resolution_rate_pct: number | null
  median_resolution_hours: number | null
  overdue_timestamp_count: number
  department_count: number
}

export interface SyntheticHistoricalDepartmentSummary {
  department_id: string
  department_code: string
  department_name: string
  data_provenance: 'SYNTHETIC_DEMO'
  total_records: number
  resolved_or_closed_count: number
  active_count: number
  avg_resolution_days: number | null
}

export interface MetricDefinitionInfo {
  metric_id: string
  label: string
  definition: string
  numerator: string
  denominator: string
  availability: 'live' | 'unavailable'
  attribution_rule: string
}

export interface DepartmentPerformanceFilters {
  date_from?: string
  date_to?: string
  department_ids?: string[]
  metrics?: PerformanceMetricId[]
  category?: string
  jurisdiction_id?: string
}

export interface DepartmentPerformanceResponse {
  generated_at: string
  actor_user_id: string
  actor_roles: string[]
  can_compare_departments: boolean
  department_attribution: 'current_department_assignment'
  suppression_threshold: number
  data_provenance: 'LIVE_OPERATIONAL'
  summary: DepartmentPerformanceSummary
  departments: DepartmentPerformanceMetrics[]
  synthetic_historical: SyntheticHistoricalDepartmentSummary[]
  metric_definitions: MetricDefinitionInfo[]
  unavailable_metrics: SlaMetricSlot[]
  data_quality_warnings: string[]
  filter_options: OfficerQueueFilterOptions
  applied_filters: {
    date_from: string | null
    date_to: string | null
    department_ids: string[]
    metrics: PerformanceMetricId[]
    category: string | null
    jurisdiction_id: string | null
  }
  is_empty: boolean
}

export type CalendarViewMode = 'month' | 'week' | 'day'
export type CalendarEventType = 'SUBMISSION' | 'SLA_DUE'
export type CalendarAssignmentState = 'assigned_to_me' | 'assigned_other' | 'unassigned'
export type CalendarSlaStatus = 'verified' | 'overdue' | 'unavailable'

export interface OfficerCalendarEvent {
  event_id: string
  event_type: CalendarEventType
  event_date: string
  event_timestamp: string
  grievance_id: string
  tracking_ref: string
  title: string
  category_id: string
  category_name: string
  department_id: string
  department_name: string
  jurisdiction_id: string | null
  jurisdiction_name: string | null
  priority: PriorityLevel | null
  canonical_status: string
  status_label: string
  assignment_state: CalendarAssignmentState
  assigned_officer_key: string | null
  assigned_officer_label: string
  sla_due_at: string | null
  sla_status: CalendarSlaStatus
  is_overdue: boolean
  is_sensitive: boolean
}

export interface OfficerCalendarDaySummary {
  date: string
  total_events: number
  submission_count: number
  sla_due_count: number
  overdue_count: number
  critical_high_count: number
  unassigned_count: number
}

export interface OfficerCalendarSummary {
  total_grievances_in_period: number
  total_events: number
  assigned_count: number
  unassigned_count: number
  critical_high_count: number
  upcoming_verified_deadlines: number
  overdue_verified_deadlines: number
  missing_sla_count: number
}

export interface CalendarDataAvailability {
  timezone: string
  sla_engine_integrated: boolean
  assignment_timestamps_available: boolean
  sla_unavailable_reason: string
}

export interface OfficerWorkloadCalendarFilters {
  start_date?: string
  end_date?: string
  view?: CalendarViewMode
  department_id?: string
  officer_key?: string
  priority?: PriorityLevel | ''
  status?: string
  jurisdiction_id?: string
  assigned_scope?: AssignmentFilterScope
}

export interface OfficerWorkloadCalendarResponse {
  actor_user_id: string
  view: CalendarViewMode
  start_date: string
  end_date: string
  summary: OfficerCalendarSummary
  daily_summaries: OfficerCalendarDaySummary[]
  events: OfficerCalendarEvent[]
  officer_filter_options: OfficerFilterOption[]
  filter_options: OfficerQueueFilterOptions
  applied_filters: {
    start_date: string
    end_date: string
    view: CalendarViewMode
    department_id: string | null
    officer_id: string | null
    officer_key: string | null
    priority: PriorityLevel | null
    status: string | null
    jurisdiction_id: string | null
    assigned_scope: AssignmentFilterScope
  }
  data_availability: CalendarDataAvailability
  is_empty: boolean
}

export type AuditActorType = 'citizen' | 'officer' | 'supervisor' | 'agent' | 'system'
export type AuditProviderStatus = 'available' | 'unavailable'
export type AuditDiffChangeKind = 'added' | 'removed' | 'modified'

export interface AuditFieldDiff {
  field_name: string
  field_label: string
  before_value: string | null
  after_value: string | null
  change_kind: AuditDiffChangeKind
}

export interface AuditComparisonEvent {
  event_id: string
  grievance_id: string
  tracking_ref: string
  event_type: string
  actor_key: string | null
  actor_label: string
  actor_type: AuditActorType
  occurred_at: string
  change_reason: string | null
  source: string
  correlation_id: string | null
  changed_fields: string[]
  field_diffs: AuditFieldDiff[]
}

export interface AuditComparisonFilters {
  event_type?: string
  actor_type?: AuditActorType | ''
  field_name?: string
  date_from?: string
  date_to?: string
  limit?: number
  offset?: number
}

export interface AuditComparisonResponse {
  grievance_id: string
  tracking_ref: string
  provider_status: AuditProviderStatus
  unavailable_reason: string | null
  events: AuditComparisonEvent[]
  pagination: {
    limit: number
    offset: number
    total: number
    has_more: boolean
  }
  available_event_types: string[]
  allowed_fields: Record<string, string>
  applied_filters: {
    event_type: string | null
    actor_type: AuditActorType | null
    field_name: string | null
    date_from: string | null
    date_to: string | null
  }
  malformed_event_count: number
  is_empty: boolean
}

export type PivotDimension = 'department' | 'category' | 'jurisdiction' | 'priority' | 'status'
export type PivotMeasure =
  | 'total_intake'
  | 'active_backlog'
  | 'unassigned_backlog'
  | 'resolved_only_count'
  | 'closed_count'
  | 'resolved_or_closed_count'
  | 'resolution_rate_pct'
  | 'resolution_hours'
  | 'sla_compliance_rate_pct'
export type PivotAggregation = 'count' | 'avg' | 'median' | 'rate'
export type PivotDataSource = 'LIVE_OPERATIONAL' | 'SYNTHETIC_DEMO'

export interface PivotAxisHeader {
  key: string
  label: string
}

export interface PivotCell {
  row_key: string
  col_key: string
  value: number | null
  raw_count: number | null
  suppressed: boolean
  drillable: boolean
  unavailable: boolean
}

export interface PivotRow {
  row_key: string
  row_label: string
  cells: PivotCell[]
  row_total: number | null
  row_total_suppressed: boolean
}

export interface PivotFilters {
  row_dimension?: PivotDimension
  col_dimension?: PivotDimension | ''
  measure?: PivotMeasure
  aggregation?: PivotAggregation
  data_source?: PivotDataSource
  department_id?: string
  jurisdiction_id?: string
  category?: string
  priority?: PriorityLevel | ''
  status?: string
  date_from?: string
  date_to?: string
}

export interface PivotReportResponse {
  generated_at: string
  data_source: PivotDataSource
  row_dimension: PivotDimension
  col_dimension: PivotDimension | null
  measure: PivotMeasure
  aggregation: PivotAggregation
  measure_available: boolean
  unavailable_reason: string | null
  suppression_threshold: number
  columns: PivotAxisHeader[]
  rows: PivotRow[]
  grand_total: number | null
  filter_options: OfficerQueueFilterOptions
  applied_filters: {
    data_source: PivotDataSource
    department_id: string | null
    jurisdiction_id: string | null
    category: string | null
    priority: PriorityLevel | null
    status: string | null
    date_from: string | null
    date_to: string | null
  }
  valid_measure_aggregations: Record<string, PivotAggregation[]>
  is_empty: boolean
}

export interface PivotDrilldownCaseItem {
  id: string
  tracking_ref: string
  title: string
  category_name: string
  department_name: string
  jurisdiction_name: string | null
  priority: PriorityLevel | null
  canonical_status: string
  status_label: string
  is_assigned: boolean
  sla_due_at: string | null
  created_at: string
}

export interface PivotDrilldownResponse {
  row_dimension: PivotDimension
  row_key: string
  col_dimension: PivotDimension | null
  col_key: string | null
  measure: PivotMeasure
  total: number
  limit: number
  offset: number
  has_more: boolean
  items: PivotDrilldownCaseItem[]
}

export type TrendGrain = 'day' | 'week' | 'month'

export interface TrendPeriodBucket {
  period_start: string
  period_label: string
  intake_count: number
  active_backlog_cohort: number
  resolved_only_count: number
  closed_count: number
  resolved_or_closed_count: number
  reopened_count: number
  resolution_rate_pct: number | null
  suppressed: boolean
}

export interface CategoryTrendItem {
  category_id: string
  category_name: string
  intake_count: number | null
  suppressed: boolean
}

export interface DepartmentTrendSeries {
  department_id: string
  department_name: string
  buckets: TrendPeriodBucket[]
}

export interface TrendsFilters {
  grain?: TrendGrain
  data_source?: PivotDataSource
  department_id?: string
  jurisdiction_id?: string
  category?: string
  priority?: PriorityLevel | ''
  status?: string
  date_from?: string
  date_to?: string
}

export interface HistoricalTrendsResponse {
  generated_at: string
  grain: TrendGrain
  data_source: PivotDataSource
  can_compare_departments: boolean
  suppression_threshold: number
  series: TrendPeriodBucket[]
  department_series: DepartmentTrendSeries[]
  category_breakdown: CategoryTrendItem[]
  unavailable_metrics: SlaMetricSlot[]
  metric_definitions: MetricDefinitionInfo[]
  filter_options: OfficerQueueFilterOptions
  applied_filters: {
    grain: TrendGrain
    data_source: PivotDataSource
    department_id: string | null
    jurisdiction_id: string | null
    category: string | null
    priority: PriorityLevel | null
    status: string | null
    date_from: string | null
    date_to: string | null
  }
  is_empty: boolean
}

export interface ScorecardMetricEntry {
  metric_id: string
  label: string
  definition: string
  numerator: string
  denominator: string
  value: number | null
  unit: string
  availability: 'live' | 'unavailable'
  unavailable_reason: string | null
  data_provenance: 'LIVE_OPERATIONAL' | 'UNAVAILABLE'
}

export interface DepartmentScorecard {
  department_id: string
  department_code: string
  department_name: string
  reporting_period_from: string | null
  reporting_period_to: string | null
  data_provenance: 'LIVE_OPERATIONAL'
  metrics: ScorecardMetricEntry[]
  data_quality: DataQualitySummary
}

export interface ScorecardFilters {
  department_id?: string
  jurisdiction_id?: string
  category?: string
  date_from?: string
  date_to?: string
}

export interface DepartmentScorecardsResponse {
  generated_at: string
  can_compare_departments: boolean
  department_attribution: 'current_department_assignment'
  reporting_period_from: string | null
  reporting_period_to: string | null
  scorecards: DepartmentScorecard[]
  unavailable_metrics: SlaMetricSlot[]
  data_quality_warnings: string[]
  filter_options: OfficerQueueFilterOptions
  is_empty: boolean
}
