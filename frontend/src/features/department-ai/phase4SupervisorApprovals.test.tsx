import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { SupervisorOrchestrationPage } from './SupervisorOrchestrationPage'
import * as deptAiApi from './api'
import type { StaffSupervisorOverviewResponse } from './types'

vi.mock('./api')

const DEPT_ROADS = '10000000-0000-0000-0000-000000000001'
const DEPT_PARKS = '10000000-0000-0000-0000-000000000003'

const SAMPLE_OVERVIEW: StaffSupervisorOverviewResponse = {
  work_items: [
    {
      work_item: {
        id: 'wi-1',
        grievance_id: 'g-1',
        triage_run_id: null,
        department_id: DEPT_PARKS,
        department_agent_id: 'agent-parks',
        pinned_revision_id: 'rev-1',
        workflow_run_id: 'wf-1',
        workflow_job_id: null,
        jurisdiction_id: null,
        priority: 'HIGH',
        status: 'QUEUED_FOR_EMPLOYEE',
        blocked_reason: null,
        safe_summary: 'Inspect park gate hazard',
        created_at: '2026-12-04T09:00:00Z',
        updated_at: '2026-12-04T09:00:00Z',
      },
      tracking_ref: 'LS-2026-SUP01',
      grievance_title: 'Broken park gate latch',
      grievance_status: 'IN_PROGRESS',
      department_code: 'DEPT-PARKS',
      department_name: 'Parks & Urban Forestry',
      employee_name: 'Parks Caretaker AI',
      pinned_revision_number: 1,
      employee_run_id: null,
      attempt_count: 0,
      result_summary: null,
      error_code: null,
      error_detail: null,
      started_at: null,
      completed_at: null,
      tool_receipts: [],
    },
  ],
  assignments: [
    {
      id: 'asg-root',
      root_id: 'asg-root',
      parent_id: null,
      depth: 0,
      assignment_kind: 'supervisor_root',
      grievance_id: 'g-1',
      tracking_ref: 'LS-2026-SUP01',
      work_item_id: null,
      requester_user_id: 'sup-1',
      requester_role: 'supervisor',
      requester_department_id: DEPT_ROADS,
      target_department_id: DEPT_ROADS,
      target_department_code: 'DEPT-ROADS',
      target_department_name: 'Roads & Highways',
      target_jurisdiction_id: null,
      target_department_agent_id: null,
      pinned_revision_id: null,
      pinned_revision_number: null,
      workflow_run_id: 'wf-1',
      workflow_job_id: null,
      employee_run_id: null,
      correlation_id: 'corr-1',
      idempotency_key: 'sup-1',
      brief: 'Coordinate roadside and park boundary inspection',
      allowed_scope: {},
      status: 'waiting_approval',
      outcome: 'needs_approval',
      outcome_detail: null,
      result_summary: null,
      executions: 1,
      restarts: 0,
      max_depth: 2,
      max_children: 4,
      max_steps: 8,
      max_tool_calls: 12,
      timeout_seconds: 45,
      children_spawned: 1,
      started_at: '2026-12-04T09:00:00Z',
      last_activity_at: '2026-12-04T09:01:00Z',
      finished_at: null,
      created_at: '2026-12-04T09:00:00Z',
      updated_at: '2026-12-04T09:01:00Z',
    },
  ],
  approvals: [
    {
      id: 'apr-1',
      assignment_id: 'asg-root',
      work_item_id: 'wi-1',
      run_id: 'run-1',
      grievance_id: 'g-1',
      tracking_ref: 'LS-2026-SUP01',
      department_id: DEPT_PARKS,
      department_name: 'Parks & Urban Forestry',
      jurisdiction_id: null,
      requesting_agent_id: 'agent-parks',
      requesting_employee_name: 'Parks Caretaker AI',
      requesting_revision_id: 'rev-1',
      requested_by_user_id: 'sup-1',
      tool_name: 'status.propose',
      action_type: 'PROPOSE_STATUS_TRANSITION',
      target_table: 'app.grievances',
      target_id: 'g-1',
      action_payload: { to_status: 'RESOLUTION_PENDING_REVIEW' },
      action_digest: 'a'.repeat(64),
      expected_case_version: 2,
      scope_snapshot: { department_id: DEPT_PARKS },
      rationale: 'Gate latch replaced and verified by field note.',
      status: 'PENDING',
      expires_at: '2026-12-04T15:00:00Z',
      decided_by_user_id: null,
      decided_at: null,
      decision_note: null,
      executed_at: null,
      execution_idempotency_key: 'approval:run-1:c1',
      execution_result: null,
      created_at: '2026-12-04T09:01:00Z',
      updated_at: '2026-12-04T09:01:00Z',
    },
  ],
  execution_events: [
    {
      seq_id: 101,
      event_type: 'department_employee.approval_requested',
      actor_kind: 'agent',
      occurred_at: '2026-12-04T09:01:00Z',
      safe_payload: { approval_id: 'apr-1' },
    },
  ],
}

describe('Phase 4 Supervisor Orchestration, Delegation Tree & Human Approvals UI', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('renders pending AI approvals, delegation tree, work items, and executes supervisor approval', async () => {
    vi.mocked(deptAiApi.fetchStaffAiOverview).mockResolvedValue(SAMPLE_OVERVIEW)
    vi.mocked(deptAiApi.decideAiApproval).mockResolvedValue({
      approval: { ...SAMPLE_OVERVIEW.approvals[0], status: 'EXECUTED' },
      execution_performed: true,
      resumed_work_item: null,
      execution_events: SAMPLE_OVERVIEW.execution_events,
    })

    render(<SupervisorOrchestrationPage />)

    await waitFor(() => {
      expect(screen.getByText('Parks Caretaker AI')).toBeInTheDocument()
    })
    expect(screen.getByText('Propose Status Transition')).toBeInTheDocument()
    expect(screen.getByText('Coordinate roadside and park boundary inspection')).toBeInTheDocument()
    expect(screen.getByText('department_employee.approval_requested')).toBeInTheDocument()

    // Inspect payload details toggle
    fireEvent.click(screen.getByRole('button', { name: /Inspect Action/i }))
    expect(screen.getByText(/RESOLUTION_PENDING_REVIEW/)).toBeInTheDocument()

    // Approve & execute
    fireEvent.change(screen.getByLabelText('Approval note for LS-2026-SUP01'), {
      target: { value: 'Confirmed replacement photo matches park gate.' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Approve & Execute/i }))

    await waitFor(() => {
      expect(deptAiApi.decideAiApproval).toHaveBeenCalledWith('apr-1', {
        decision: 'approve',
        decision_note: 'Confirmed replacement photo matches park gate.',
        expected_case_version: 2,
      })
    })
  })
})
