import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as deptAiApi from './api'
import { StaffTriageQueueSection } from './components/StaffTriageQueueSection'
import { TriageRoutingReviewCard } from './components/TriageRoutingReviewCard'
import type {
  ClassificationCatalogue,
  GrievanceTriageRunRecord,
  StaffTriageDetailResponse,
  StaffTriageQueueResponse,
} from './types'

vi.mock('./api')

const DEPT_ROADS = '10000000-0000-0000-0000-000000000001'
const DEPT_PARKS = '10000000-0000-0000-0000-000000000003'
const JUR_CENTRAL = '20000000-0000-0000-0000-000000000001'

const SAMPLE_CATALOGUE: ClassificationCatalogue = {
  catalogue_version: 'dbcat-test-v1',
  departments: [
    {
      department_id: DEPT_ROADS,
      source_department_id: 'DEPT-ROADS',
      department_name: 'Roads & Highways',
      service_scope: 'Arterial roads',
      jurisdiction_ids: [JUR_CENTRAL],
    },
    {
      department_id: DEPT_PARKS,
      source_department_id: 'DEPT-PARKS',
      department_name: 'Parks & Urban Forestry',
      service_scope: 'Parks and fallen trees',
      jurisdiction_ids: [JUR_CENTRAL],
    },
  ],
  categories: [
    {
      category_id: 'CAT-ROADS-01',
      category_name: 'Roads',
      subcategory: 'Road Surface Damage',
      responsible_department_id: DEPT_ROADS,
      source_department_id: 'DEPT-ROADS',
      department_name: 'Roads & Highways',
      service_scope: 'Arterial roads',
      sla_days: 5,
      sensitive: false,
      identity_hiding: false,
      default_priority: 'MEDIUM',
      auto_resolution_allowed: true,
      policy_note: 'Roads SLA: 5 days',
    },
    {
      category_id: 'CAT-PARKS-01',
      category_name: 'Parks',
      subcategory: 'Fallen Trees',
      responsible_department_id: DEPT_PARKS,
      source_department_id: 'DEPT-PARKS',
      department_name: 'Parks & Urban Forestry',
      service_scope: 'Parks and fallen trees',
      sla_days: 4,
      sensitive: false,
      identity_hiding: false,
      default_priority: 'HIGH',
      auto_resolution_allowed: true,
      policy_note: 'Parks SLA: 4 days',
    },
  ],
  jurisdictions: [
    {
      id: JUR_CENTRAL,
      jurisdiction_code: 'NANDED-CENTRAL',
      name: 'Nanded Central',
      jurisdiction_level: 'zone',
    },
  ],
}

const SAMPLE_RUN: GrievanceTriageRunRecord = {
  id: '90000000-0000-0000-0000-000000000001',
  grievance_id: '80000000-0000-0000-0000-000000000001',
  tracking_ref: 'LS-2026-P3UI1',
  grievance_title: 'Fallen banyan branch inside Nehru Park',
  grievance_status: 'TRIAGE_PENDING',
  grievance_version: 1,
  current_category_id: 'CAT-ROADS-01',
  current_department_id: DEPT_ROADS,
  current_department_code: 'DEPT-ROADS',
  current_department_name: 'Roads & Highways',
  current_jurisdiction_id: JUR_CENTRAL,
  current_jurisdiction_name: 'Nanded Central',
  is_sensitive: false,
  identity_hiding: false,
  workflow_run_id: '70000000-0000-0000-0000-000000000001',
  workflow_job_id: '70000000-0000-0000-0000-000000000002',
  correlation_id: '70000000-0000-0000-0000-000000000003',
  idempotency_key: 'classify:test:v1',
  classification_status: 'NEEDS_REVIEW',
  provider_name: 'google_gemini',
  model_name: 'gemini-3.5-flash-lite',
  prompt_version: 'dept-classifier-v1',
  catalogue_version: 'dbcat-test-v1',
  policy_version: 'CATEGORY_MASTER_V1',
  recommended_category_id: 'CAT-PARKS-01',
  recommended_subcategory: 'Fallen Trees',
  recommended_department_id: DEPT_PARKS,
  recommended_department_code: 'DEPT-PARKS',
  recommended_jurisdiction_id: JUR_CENTRAL,
  recommended_jurisdiction_code: 'NANDED-CENTRAL',
  recommended_priority: 'HIGH',
  confidence: 0.91,
  confidence_band: 'high',
  rationale: 'Fallen tree inside park falls under Parks & Urban Forestry.',
  uncertainty_reasons: [],
  missing_details: [],
  validation_outcome: 'POLICY_RESTRICTED',
  validation_errors: [],
  requires_human_review: true,
  review_reasons: ['CROSS_DEPARTMENT_REROUTE_REQUIRES_CONFIRMATION'],
  dispatch_status: 'EMPLOYEE_PAUSED',
  target_department_agent_id: null,
  target_agent_revision_id: null,
  dispatched_work_item_id: null,
  human_review_status: 'PENDING',
  reviewed_by_user_id: null,
  reviewed_at: null,
  review_note: null,
  error_code: null,
  error_detail: null,
  created_at: '2026-12-04T08:00:00Z',
  updated_at: '2026-12-04T08:00:00Z',
}

describe('Phase 3 Staff Triage Queue & Routing Review UI', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('displays triage run details, blocked employee state, execution trace, and confirms routing', async () => {
    const detailResp: StaffTriageDetailResponse = {
      triage_run: SAMPLE_RUN,
      work_item: {
        id: '60000000-0000-0000-0000-000000000001',
        grievance_id: SAMPLE_RUN.grievance_id,
        triage_run_id: SAMPLE_RUN.id,
        department_id: DEPT_PARKS,
        department_agent_id: null,
        pinned_revision_id: null,
        workflow_run_id: SAMPLE_RUN.workflow_run_id,
        workflow_job_id: null,
        jurisdiction_id: JUR_CENTRAL,
        priority: 'HIGH',
        status: 'BLOCKED_EMPLOYEE_UNAVAILABLE',
        blocked_reason: 'Department AI employee is currently paused.',
        safe_summary: 'Fallen tree inside Nehru Park',
        created_at: '2026-12-04T08:00:00Z',
        updated_at: '2026-12-04T08:00:00Z',
      },
      execution_events: [
        {
          seq_id: 1,
          event_type: 'grievance.classification_completed',
          actor_kind: 'system',
          occurred_at: '2026-12-04T08:00:00Z',
          safe_payload: { validation_outcome: 'POLICY_RESTRICTED' },
        },
      ],
      catalogue: SAMPLE_CATALOGUE,
    }
    vi.mocked(deptAiApi.fetchStaffTriageDetail).mockResolvedValue(detailResp)
    vi.mocked(deptAiApi.submitRoutingReview).mockResolvedValue({
      grievance_id: SAMPLE_RUN.grievance_id,
      tracking_ref: SAMPLE_RUN.tracking_ref,
      category_id: 'CAT-PARKS-01',
      department_id: DEPT_PARKS,
      jurisdiction_id: JUR_CENTRAL,
      priority: 'HIGH',
      is_sensitive: false,
      identity_hiding: false,
      status: 'ROUTED',
      version: 2,
      dispatch_status: 'DISPATCHED_TO_EMPLOYEE',
      work_item_id: '60000000-0000-0000-0000-000000000099',
    })

    const onUpdated = vi.fn()
    render(<TriageRoutingReviewCard grievanceRefOrId="LS-2026-P3UI1" onRoutingUpdated={onUpdated} />)

    await waitFor(() => {
      expect(screen.getByText('CAT-PARKS-01')).toBeInTheDocument()
    })
    expect(screen.getByText(/Department AI employee is currently paused/)).toBeInTheDocument()
    expect(screen.getByText('grievance.classification_completed')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Staff Review Rationale Note'), {
      target: { value: 'Confirmed park branch cleanup goes to Parks department.' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Confirm AI Recommendation/i }))

    await waitFor(() => {
      expect(deptAiApi.submitRoutingReview).toHaveBeenCalledWith(
        'LS-2026-P3UI1',
        expect.objectContaining({
          action: 'confirm',
          category_id: 'CAT-PARKS-01',
          review_note: 'Confirmed park branch cleanup goes to Parks department.',
        }),
      )
    })
    expect(onUpdated).toHaveBeenCalled()
  })

  it('renders StaffTriageQueueSection filterable rows and opens inline review drawer', async () => {
    const queueResp: StaffTriageQueueResponse = {
      items: [SAMPLE_RUN],
      work_items: [],
      catalogue: SAMPLE_CATALOGUE,
    }
    vi.mocked(deptAiApi.fetchStaffTriageQueue).mockResolvedValue(queueResp)
    vi.mocked(deptAiApi.fetchStaffTriageDetail).mockResolvedValue({
      triage_run: SAMPLE_RUN,
      work_item: null,
      execution_events: [],
      catalogue: SAMPLE_CATALOGUE,
    })

    render(<StaffTriageQueueSection />)

    await waitFor(() => {
      expect(screen.getByText('LS-2026-P3UI1')).toBeInTheDocument()
    })
    expect(screen.getByText('CROSS_DEPARTMENT_REROUTE_REQUIRES_CONFIRMATION')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Review & Route/i }))
    await waitFor(() => {
      expect(
        screen.getByRole('region', { name: /AI Classification and Routing Review/i }),
      ).toBeInTheDocument()
    })
  })
})
