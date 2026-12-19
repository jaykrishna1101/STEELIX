import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from './api'
import { DepartmentProvisioningAndSplitPanel } from './components/DepartmentProvisioningAndSplitPanel'
import { OperationsControlPanel } from './components/OperationsControlPanel'
import { RevisionHistoryPanel } from './components/ValidationBanner'

vi.mock('./api', async () => {
  const actual = await vi.importActual<typeof import('./api')>('./api')
  return {
    ...actual,
    fetchAdminOperations: vi.fn(),
    retryWorkflowJob: vi.fn(),
    deadLetterWorkflowJob: vi.fn(),
    cancelAiRun: vi.fn(),
    createAdminDepartment: vi.fn(),
    fetchDepartmentSplitPlans: vi.fn(),
    previewDepartmentSplit: vi.fn(),
    applyDepartmentSplit: vi.fn(),
  }
})

describe('Phase 7 Operations Controls, Rollback & Department Split UI', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('displays real unconfigured provider status, daily budgets, and executes DLQ retry & run cancellation', async () => {
    vi.mocked(api.fetchAdminOperations).mockResolvedValue({
      scope: 'platform_admin',
      providers: [
        {
          provider_id: 'google_gemini',
          configured: false,
          model_name: 'gemini-2.5-flash',
          status: 'unconfigured',
          detail: 'Gemini / LLM provider credentials not configured.',
        },
      ],
      queue_health: {
        pending_jobs: 1,
        leased_jobs: 0,
        stale_leased_jobs: 0,
        failed_jobs: 0,
        dead_letter_jobs: 1,
        completed_jobs: 4,
        status: 'degraded',
      },
      knowledge_health: {
        total_sources: 2,
        indexed_sources: 2,
        stale_sources: 0,
        failed_sources: 0,
        revoked_sources: 0,
        status: 'healthy',
      },
      connector_health: {
        total_connectors: 1,
        verified_connectors: 1,
        failed_connectors: 0,
        unverified_connectors: 0,
        mailboxes_connected: 0,
        mailboxes_error: 0,
      },
      employees: [
        {
          department_id: 'dept-roads',
          source_department_id: 'DEPT-ROADS',
          department_name: 'Roads & Bridges',
          lifecycle_status: 'active',
          employee_id: 'emp-roads',
          employee_name: 'Roads AI Coordinator',
          status: 'active',
          draft_version: 2,
          active_published_revision_id: 'rev-1',
          active_published_revision_number: 1,
          daily_runs_used: 3,
          max_daily_runs: 100,
          max_steps_per_run: 8,
          max_tool_calls_per_run: 12,
          timeout_seconds: 45,
        },
      ],
      failed_or_dead_letter_jobs: [
        {
          id: 'job-dlq-1',
          job_type: 'department_work',
          grievance_id: 'gr-1',
          tracking_ref: 'LOK-2026-0199',
          department_id: 'dept-roads',
          department_name: 'Roads & Bridges',
          status: 'DEAD_LETTER',
          attempt_count: 3,
          last_error_code: 'MODEL_TIMEOUT',
          lease_until: null,
          is_stale_lease: false,
          updated_at: '2026-12-04T15:00:00Z',
        },
      ],
      active_or_blocked_runs: [
        {
          run_id: 'run-wait-1',
          run_kind: 'department_work',
          department_id: 'dept-roads',
          department_name: 'Roads & Bridges',
          grievance_id: 'gr-2',
          tracking_ref: 'LOK-2026-0200',
          status: 'WAITING_FOR_APPROVAL',
          pinned_revision_id: 'rev-1',
          pinned_revision_number: 1,
          steps_used: 3,
          tool_calls_used: 2,
          error_code: null,
          error_detail: null,
          started_at: '2026-12-04T15:10:00Z',
          created_at: '2026-12-04T15:10:00Z',
        },
      ],
      pending_approvals_count: 1,
      recent_audit_events: [
        {
          id: 'audit-1',
          actor_kind: 'admin',
          action: 'department_ai.revision_rolled_back',
          target_table: 'app.department_agents',
          target_id: 'emp-roads',
          outcome: 'SUCCEEDED',
          metadata: {},
          created_at: '2026-12-04T15:05:00Z',
        },
      ],
    })

    vi.mocked(api.retryWorkflowJob).mockResolvedValue({
      id: 'job-dlq-1',
      job_type: 'department_work',
      grievance_id: 'gr-1',
      tracking_ref: 'LOK-2026-0199',
      department_id: 'dept-roads',
      department_name: 'Roads & Bridges',
      status: 'PENDING',
      attempt_count: 0,
      last_error_code: null,
      lease_until: null,
      is_stale_lease: false,
      updated_at: '2026-12-04T15:20:00Z',
    })
    vi.mocked(api.cancelAiRun).mockResolvedValue({
      run_id: 'run-wait-1',
      run_kind: 'department_work',
      department_id: 'dept-roads',
      department_name: 'Roads & Bridges',
      grievance_id: 'gr-2',
      tracking_ref: 'LOK-2026-0200',
      status: 'CANCELLED',
      pinned_revision_id: 'rev-1',
      pinned_revision_number: 1,
      steps_used: 3,
      tool_calls_used: 2,
      error_code: 'CANCELLED_BY_OPERATOR',
      error_detail: 'Operator intervention',
      started_at: '2026-12-04T15:10:00Z',
      created_at: '2026-12-04T15:10:00Z',
    })

    render(<OperationsControlPanel scope="platform_admin" />)

    await waitFor(() => {
      expect(screen.getByText('Status: DEGRADED')).toBeInTheDocument()
      expect(screen.getByText('unconfigured')).toBeInTheDocument()
      expect(screen.getByText('3 / 100')).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: 'Force Retry DLQ' }))
    const retryDialog = await screen.findByRole('dialog', { name: /Confirm Force Retry DLQ/i })
    expect(within(retryDialog).getByText(/Resets attempt_count to 0/i)).toBeInTheDocument()
    fireEvent.click(within(retryDialog).getByRole('button', { name: /Confirm Force Retry/i }))
    await waitFor(() => {
      expect(api.retryWorkflowJob).toHaveBeenCalledWith('job-dlq-1', {
        force: true,
        reason: 'Operator intervention',
      })
    })

    fireEvent.click(screen.getByRole('button', { name: 'Cancel Run' }))
    const cancelDialog = await screen.findByRole('dialog', { name: /Confirm AI Run Cancellation/i })
    expect(within(cancelDialog).getByText(/CANCELLED_BY_OPERATOR/i)).toBeInTheDocument()
    fireEvent.click(within(cancelDialog).getByRole('button', { name: /Confirm Cancel Run/i }))
    await waitFor(() => {
      expect(api.cancelAiRun).toHaveBeenCalledWith('run-wait-1', 'Operator intervention')
    })
  })

  it('offers immutable revision rollback only on non-active revisions', () => {
    const onRollback = vi.fn()
    render(
      <RevisionHistoryPanel
        activeRevisionId="rev-2"
        onRollback={onRollback}
        revisions={[
          {
            id: 'rev-2',
            department_agent_id: 'emp-1',
            department_id: 'dept-roads',
            revision_number: 2,
            content_sha256: 'b'.repeat(64),
            config_snapshot: {},
            publish_note: 'Latest',
            published_by: 'admin-1',
            published_by_email: 'admin@loksuno.gov.in',
            published_at: '2026-12-04T15:00:00Z',
          },
          {
            id: 'rev-1',
            department_agent_id: 'emp-1',
            department_id: 'dept-roads',
            revision_number: 1,
            content_sha256: 'a'.repeat(64),
            config_snapshot: {},
            publish_note: 'Baseline',
            published_by: 'admin-1',
            published_by_email: 'admin@loksuno.gov.in',
            published_at: '2026-12-04T14:00:00Z',
          },
        ]}
      />,
    )

    expect(screen.queryByRole('button', { name: 'Roll Back to v2' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Roll Back to v1' }))
    expect(onRollback).toHaveBeenCalledWith('rev-1')
  })

  it('provisions a new department and runs Preview -> Apply department split cleanly', async () => {
    const onCatalogChanged = vi.fn().mockResolvedValue(undefined)
    vi.mocked(api.fetchDepartmentSplitPlans).mockResolvedValue([])
    vi.mocked(api.createAdminDepartment).mockResolvedValue({
      department: {
        id: 'dept-lights',
        source_department_id: 'DEPT-STREETLIGHTS',
        department_name: 'Streetlight Illumination',
        service_scope: 'Civic street lamps',
        jurisdiction_type: 'WARD',
        is_exempt_24x7: false,
        jurisdiction_ids: ['jur-1'],
      },
      jurisdictions: [
        {
          id: 'jur-1',
          jurisdiction_code: 'WARD-1',
          name: 'Ward 1',
          jurisdiction_level: 'WARD',
        },
      ],
      categories: [
        {
          category_id: 'CAT-STREETLIGHT-OUTAGE',
          category_name: 'Streetlight Maintenance',
          responsible_department_id: 'dept-lights',
          sensitive: false,
          auto_resolution_allowed: false,
        },
      ],
      provisioned_employee: null,
    })

    vi.mocked(api.previewDepartmentSplit).mockResolvedValue({
      id: 'plan-1',
      source_department_id: 'dept-roads',
      source_department_code: 'DEPT-ROADS',
      source_department_name: 'Roads & Bridges',
      effective_at: '2026-12-04T16:00:00Z',
      plan_status: 'VALIDATED',
      plan_version: 1,
      successors: [
        {
          source_department_id: 'DEPT-ROADS-NORTH',
          department_name: 'Roads & Bridges — North',
          service_scope: 'North roads',
          jurisdiction_ids: ['jur-1'],
        },
        {
          source_department_id: 'DEPT-ROADS-SOUTH',
          department_name: 'Roads & Bridges — South',
          service_scope: 'South roads',
          jurisdiction_ids: ['jur-1'],
        },
      ],
      routing_rules: [
        {
          category_id: 'CAT-ROADS-POTHOLE',
          target_source_department_id: 'DEPT-ROADS-NORTH',
        },
      ],
      work_decisions: [],
      open_work_inventory: {
        open_count: 1,
        queued_count: 1,
        running_count: 0,
        waiting_approval_count: 0,
        items: [
          {
            work_item_id: 'wi-queued-1',
            grievance_id: 'gr-1',
            status: 'QUEUED_FOR_EMPLOYEE',
            jurisdiction_id: 'jur-1',
            pinned_revision_id: 'rev-1',
            is_running: false,
          },
        ],
      },
      conflicts: [],
      applied_summary: null,
      applied_at: null,
      created_at: '2026-12-04T15:50:00Z',
    })

    vi.mocked(api.applyDepartmentSplit).mockResolvedValue({
      id: 'plan-1',
      source_department_id: 'dept-roads',
      source_department_code: 'DEPT-ROADS',
      source_department_name: 'Roads & Bridges',
      effective_at: '2026-12-04T16:00:00Z',
      plan_status: 'APPLIED',
      plan_version: 2,
      successors: [],
      routing_rules: [],
      work_decisions: [],
      open_work_inventory: { open_count: 1 },
      conflicts: [],
      applied_summary: { migrated_work_items: 1 },
      applied_at: '2026-12-04T16:00:00Z',
      created_at: '2026-12-04T15:50:00Z',
    })

    render(
      <DepartmentProvisioningAndSplitPanel
        departments={[
          {
            id: 'dept-roads',
            source_department_id: 'DEPT-ROADS',
            department_name: 'Roads & Bridges',
            service_scope: 'Roads & potholes',
            jurisdiction_type: 'WARD',
            is_exempt_24x7: false,
            jurisdiction_ids: ['jur-1'],
          },
        ]}
        jurisdictions={[
          {
            id: 'jur-1',
            jurisdiction_code: 'WARD-1',
            name: 'Ward 1',
            jurisdiction_level: 'WARD',
          },
        ]}
        categories={[
          {
            category_id: 'CAT-ROADS-POTHOLE',
            category_name: 'Road Potholes',
            responsible_department_id: 'dept-roads',
            sensitive: false,
            auto_resolution_allowed: false,
          },
        ]}
        templates={[]}
        onCatalogChanged={onCatalogChanged}
      />,
    )

    fireEvent.change(screen.getByLabelText(/Department Code/i), {
      target: { value: 'DEPT-STREETLIGHTS' },
    })
    fireEvent.change(screen.getByLabelText('Department Name'), {
      target: { value: 'Streetlight Illumination' },
    })
    fireEvent.change(screen.getByLabelText('Service Scope Description'), {
      target: { value: 'Civic street lamps and poles' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Create Department' }))

    await waitFor(() => {
      expect(api.createAdminDepartment).toHaveBeenCalledTimes(1)
      expect(onCatalogChanged).toHaveBeenCalled()
    })

    fireEvent.change(screen.getByLabelText('Successor A code'), {
      target: { value: 'DEPT-ROADS-NORTH' },
    })
    fireEvent.change(screen.getByLabelText('Successor A name'), {
      target: { value: 'Roads & Bridges — North' },
    })
    fireEvent.change(screen.getByLabelText('Successor A scope'), {
      target: { value: 'North roads' },
    })
    fireEvent.change(screen.getByLabelText('Successor B code'), {
      target: { value: 'DEPT-ROADS-SOUTH' },
    })
    fireEvent.change(screen.getByLabelText('Successor B name'), {
      target: { value: 'Roads & Bridges — South' },
    })
    fireEvent.change(screen.getByLabelText('Successor B scope'), {
      target: { value: 'South roads' },
    })
    fireEvent.change(screen.getByLabelText(/Route Road Potholes to successor/i), {
      target: { value: 'A' },
    })

    fireEvent.click(screen.getByRole('button', { name: 'Preview Split Impact' }))
    await waitFor(() => {
      expect(screen.getByText('Split Plan v1')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Apply Reviewed Split' })).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: 'Apply Reviewed Split' }))
    await waitFor(() => {
      expect(screen.getByRole('dialog', { name: /Confirm Department Split Cutover/i })).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: 'Confirm Split' }))
    await waitFor(() => {
      expect(api.applyDepartmentSplit).toHaveBeenCalledWith('plan-1', {
        expected_plan_version: 1,
        idempotency_key: 'ui-split-plan-1-v1',
        work_decisions: [
          {
            work_item_id: 'wi-queued-1',
            action: 'migrate_to_successor',
            target_source_department_id: 'DEPT-ROADS-NORTH',
          },
        ],
        retire_source_department: true,
      })
    })
  })
})
