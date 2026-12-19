import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AdminAiEmployeesPage } from './AdminAiEmployeesPage'
import { OfficerAiCapabilitiesPage } from './OfficerAiCapabilitiesPage'
import * as deptAiApi from './api'
import type { MailboxConnectionView } from './types'
import * as adminApi from '../../services/adminApi'
import * as authService from '../../services/authService'
import { LokSunoApiError } from '../../services/loksunoApi'

vi.mock('./api')
vi.mock('../../services/adminApi')
vi.mock('../../services/authService')

const DEPT_ID = '11111111-1111-4111-8111-111111111111'
const JUR_ID = '22222222-2222-4222-8222-222222222222'

describe('Department AI Employees Admin & Officer Views', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('blocks non-admin users on /admin/ai-employees (403)', async () => {
    vi.mocked(adminApi.verifyAdminMe).mockRejectedValue(
      new LokSunoApiError(403, 'Active platform administrator access required.'),
    )

    render(<AdminAiEmployeesPage />)

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /Access Denied/i })).toBeInTheDocument()
    })
  })

  it('loads departments, validates, saves draft, and publishes revision in AdminAiEmployeesPage', async () => {
    vi.mocked(adminApi.verifyAdminMe).mockResolvedValue({
      is_admin: true,
      user_id: 'admin-1',
      email: 'admin@loksuno.gov.in',
    })
    vi.mocked(deptAiApi.fetchAdminAiCatalog).mockResolvedValue({
      providers: [
        {
          provider_id: 'google_gemini',
          display_name: 'Google Gemini',
          supported_models: ['gemini-2.5-flash'],
          allows_custom_model_id: true,
        },
      ],
      capabilities: [
        {
          capability_id: 'grievance_triage',
          label: 'Grievance Triage & Summary',
          description: 'Triage grievances.',
        },
      ],
      tools: [
        {
          tool_name: 'case.get',
          display_name: 'Get Grievance Record',
          category: 'read',
          risk_tier: 'low',
          requires_human_approval: false,
          supports_scope_patterns: true,
          description: 'Read grievance record',
        },
      ],
      departments: [
        {
          id: DEPT_ID,
          source_department_id: 'DEPT-WATER',
          department_name: 'Water Supply',
          service_scope: 'Water distribution',
          jurisdiction_type: 'TALUKA',
          is_exempt_24x7: true,
          jurisdiction_ids: [JUR_ID],
        },
      ],
      jurisdictions: [
        {
          id: JUR_ID,
          jurisdiction_code: 'NANDED',
          name: 'Nanded',
          jurisdiction_level: 'TALUKA',
        },
      ],
      category_policies: [],
    })
    vi.mocked(deptAiApi.fetchAiTemplates).mockResolvedValue([])
    vi.mocked(deptAiApi.fetchDepartmentAiEmployees).mockResolvedValue([])
    vi.mocked(deptAiApi.validateDepartmentAiDraft).mockResolvedValue({
      valid: true,
      publish_ready: true,
      errors: [],
      warnings: [],
      department_id: DEPT_ID,
      department_name: 'Water Supply',
      resolved_jurisdictions: [
        {
          id: JUR_ID,
          jurisdiction_code: 'NANDED',
          name: 'Nanded',
          jurisdiction_level: 'TALUKA',
        },
      ],
      effective_prompt_preview: '[Identity]\nName: Water Supply AI Coordinator',
      effective_permissions: {
        allowed_tools: ['case.get'],
        approval_required_tools: [],
        denied_tools: [],
        configured_connectors: 0,
        verified_connectors: 0,
        sensitive_auto_close_blocked: true,
        sensitive_human_review_required: true,
      },
      content_sha256: 'a'.repeat(64),
    })

    const savedEmployee = {
      id: '33333333-3333-4333-8333-333333333333',
      department_id: DEPT_ID,
      department_name: 'Water Supply',
      source_department_id: 'DEPT-WATER',
      template_id: null,
      template_version_id: null,
      employee_name: 'Water Supply AI Coordinator',
      purpose: 'Assist Water Supply staff.',
      instructions: 'Escalate contamination immediately.',
      model_provider: 'google_gemini' as const,
      model_name: 'gemini-2.5-flash',
      temperature: 0.2,
      scope_mode: 'department_all' as const,
      jurisdiction_ids: [],
      resolved_jurisdictions: [],
      enabled_capabilities: ['grievance_triage'],
      tool_grants: [
        { tool_name: 'case.get', permission_mode: 'allow' as const, scope_patterns: [], constraints: {} },
      ],
      connector_bindings: [],
      operational_limits: {
        max_steps_per_run: 8,
        max_tool_calls_per_run: 12,
        max_daily_runs: 200,
        max_tokens_per_run: 8192,
        timeout_seconds: 45,
      },
      escalation_policy: {
        approval_mode: 'strict_human_approval' as const,
        require_human_approval_for: ['status.propose'],
        escalation_role: 'supervisor' as const,
        sla_breach_escalate_minutes: 120,
        allow_auto_close_sensitive: false,
        allow_auto_reject: false,
        bypass_human_review_on_sensitive: false,
      },
      status: 'draft' as const,
      draft_version: 1,
      active_published_revision_id: null,
      active_published_revision: null,
      updated_by: 'admin-1',
      created_at: '2026-12-03T10:00:00Z',
      updated_at: '2026-12-03T10:00:00Z',
    }

    vi.mocked(deptAiApi.saveDepartmentAiDraft).mockResolvedValue(savedEmployee)
    vi.mocked(deptAiApi.publishDepartmentAiEmployee).mockResolvedValue({
      employee: {
        ...savedEmployee,
        status: 'active',
        active_published_revision_id: '44444444-4444-4444-8444-444444444444',
      },
      published_revision: {
        id: '44444444-4444-4444-8444-444444444444',
        department_agent_id: savedEmployee.id,
        department_id: DEPT_ID,
        revision_number: 1,
        config_snapshot: {},
        content_sha256: 'b'.repeat(64),
        publish_note: 'Initial Water publish',
        published_by: 'admin-1',
        published_by_email: 'admin@loksuno.gov.in',
        published_at: '2026-12-03T10:05:00Z',
      },
    })
    vi.mocked(deptAiApi.fetchDepartmentAiRevisions).mockResolvedValue([])
    vi.mocked(authService.signOutCitizenSession).mockResolvedValue({ ok: true })

    render(<AdminAiEmployeesPage />)

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Water Supply' })).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: /Validate & Preview/i }))
    await waitFor(() => {
      expect(screen.getByText(/Draft validated cleanly/i)).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: /Preview & Publish/i }))
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Publish Revision/i })).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: /Publish Revision/i }))
    await waitFor(() => {
      expect(screen.getByText(/Published immutable revision v1 for Water Supply/i)).toBeInTheDocument()
    })
    expect(deptAiApi.publishDepartmentAiEmployee).toHaveBeenCalledWith(DEPT_ID, '', 1)
  })

  it('allows creating a template and customizing another department independently', async () => {
    const DEPT_B_ID = '55555555-5555-4555-8555-555555555555'
    vi.mocked(adminApi.verifyAdminMe).mockResolvedValue({
      is_admin: true,
      user_id: 'admin-1',
      email: 'admin@loksuno.gov.in',
    })
    vi.mocked(deptAiApi.fetchAdminAiCatalog).mockResolvedValue({
      providers: [
        {
          provider_id: 'google_gemini',
          display_name: 'Google Gemini',
          supported_models: ['gemini-2.5-flash'],
          allows_custom_model_id: true,
        },
      ],
      capabilities: [
        {
          capability_id: 'grievance_triage',
          label: 'Grievance Triage & Summary',
          description: 'Triage grievances.',
        },
      ],
      tools: [
        {
          tool_name: 'case.get',
          display_name: 'Get Grievance Record',
          category: 'read',
          risk_tier: 'low',
          requires_human_approval: false,
          supports_scope_patterns: true,
          description: 'Read grievance record',
        },
      ],
      departments: [
        {
          id: DEPT_ID,
          source_department_id: 'DEPT-WATER',
          department_name: 'Water Supply',
          service_scope: 'Water distribution',
          jurisdiction_type: 'TALUKA',
          is_exempt_24x7: true,
          jurisdiction_ids: [JUR_ID],
        },
        {
          id: DEPT_B_ID,
          source_department_id: 'DEPT-ROADS',
          department_name: 'Roads & Bridges',
          service_scope: 'Road repair',
          jurisdiction_type: 'TALUKA',
          is_exempt_24x7: false,
          jurisdiction_ids: [JUR_ID],
        },
      ],
      jurisdictions: [
        {
          id: JUR_ID,
          jurisdiction_code: 'NANDED',
          name: 'Nanded',
          jurisdiction_level: 'TALUKA',
        },
      ],
      category_policies: [],
    })
    vi.mocked(deptAiApi.fetchAiTemplates).mockResolvedValue([])
    vi.mocked(deptAiApi.fetchDepartmentAiEmployees).mockResolvedValue([])
    vi.mocked(deptAiApi.createAiTemplate).mockResolvedValue({
      id: 'tmpl-1',
      template_key: 'civic_base',
      display_name: 'Civic Base Template',
      description: 'Base',
      category_scope: [],
      is_active: true,
      latest_version: {
        id: 'tmpl-ver-1',
        template_id: 'tmpl-1',
        version_number: 1,
        default_purpose: 'Assist civic staff.',
        default_instructions: 'Follow civic SLA rules.',
        default_provider: 'google_gemini',
        default_model: 'gemini-2.5-flash',
        default_capabilities: ['grievance_triage'],
        default_tool_grants: [
          { tool_name: 'case.get', permission_mode: 'allow', scope_patterns: [], constraints: {} },
        ],
        default_operational_limits: {
          max_steps_per_run: 8,
          max_tool_calls_per_run: 12,
          max_daily_runs: 200,
          max_tokens_per_run: 8192,
          timeout_seconds: 45,
        },
        default_escalation_policy: {
          approval_mode: 'strict_human_approval',
          require_human_approval_for: ['status.propose'],
          escalation_role: 'supervisor',
          sla_breach_escalate_minutes: 120,
          allow_auto_close_sensitive: false,
          allow_auto_reject: false,
          bypass_human_review_on_sensitive: false,
        },
        content_sha256: 'c'.repeat(64),
        created_by: 'admin-1',
        created_at: '2026-12-03T10:00:00Z',
      },
      created_at: '2026-12-03T10:00:00Z',
      updated_at: '2026-12-03T10:00:00Z',
    })

    render(<AdminAiEmployeesPage />)

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Water Supply' })).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: /Save Draft as Template/i }))
    fireEvent.change(screen.getByPlaceholderText(/template_key/i), {
      target: { value: 'civic_base' },
    })
    fireEvent.change(screen.getByPlaceholderText(/Template display name/i), {
      target: { value: 'Civic Base Template' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Create' }))

    await waitFor(() => {
      expect(screen.getByText(/Created reusable template "Civic Base Template"/i)).toBeInTheDocument()
    })

    // Switch to Roads & Bridges, apply template, and customize employee name independently
    fireEvent.click(screen.getByRole('button', { name: /Roads & Bridges/i }))
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Roads & Bridges' })).toBeInTheDocument()
    })
    fireEvent.change(screen.getByLabelText(/Apply Reusable Template/i), {
      target: { value: 'tmpl-1' },
    })
    expect((screen.getByLabelText(/Employee Name/i) as HTMLInputElement).value).toBe(
      'Roads & Bridges AI Coordinator',
    )
    expect((screen.getByLabelText(/Purpose Statement/i) as HTMLTextAreaElement).value).toBe(
      'Assist civic staff.',
    )
  })

  it('renders read-only published capabilities and unverified health honestly for officers', async () => {
    vi.mocked(deptAiApi.fetchOfficerAiCapabilities).mockResolvedValue({
      actor_user_id: 'officer-1',
      staff_departments: [
        {
          department_id: DEPT_ID,
          department_name: 'Water Supply',
          source_department_id: 'DEPT-WATER',
          published: true,
          employee_name: 'Water Triage Coordinator',
          purpose: 'Assist Water Supply staff.',
          model_provider: 'google_gemini',
          model_name: 'gemini-2.5-flash',
          scope_mode: 'selected_jurisdictions',
          jurisdictions: [
            {
              id: JUR_ID,
              jurisdiction_code: 'NANDED',
              name: 'Nanded',
              jurisdiction_level: 'TALUKA',
            },
          ],
          enabled_capabilities: ['grievance_triage'],
          tool_grants: [
            {
              tool_name: 'case.get',
              display_name: 'Get Grievance Record',
              permission_mode: 'allow',
              scope_patterns: [],
              requires_human_approval: false,
            },
          ],
          configured_connections: [
            {
              connector_key: 'water-gis',
              connector_type: 'mcp',
              display_name: 'Water Valve GIS',
              scopes: ['valves.read'],
              is_enabled: true,
              verification_status: 'unverified',
              last_health_check_at: null,
              last_health_detail: 'Not verified yet.',
            },
          ],
          approval_requirements: {
            approval_mode: 'strict_human_approval',
            require_human_approval_for: ['status.propose'],
            escalation_role: 'supervisor',
            sla_breach_escalate_minutes: 120,
            allow_auto_close_sensitive: false,
            allow_auto_reject: false,
            bypass_human_review_on_sensitive: false,
          },
          published_revision_id: '44444444-4444-4444-8444-444444444444',
          published_revision_number: 2,
          published_at: '2026-12-03T10:05:00Z',
          runtime_health: {
            status: 'unverified',
            detail: '1 connector binding(s) configured but none have passed a backend verification check.',
            source: 'unverified_configuration',
            checked_at: null,
          },
        },
      ],
    })

    render(<OfficerAiCapabilitiesPage />)

    await waitFor(() => {
      expect(screen.getByText('Water Triage Coordinator')).toBeInTheDocument()
    })
    expect(screen.getByText(/^v2$/i)).toBeInTheDocument()
    expect(screen.getByText('Water Valve GIS')).toBeInTheDocument()
    expect(screen.getAllByText(/^Unverified$/i).length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText(/Get Grievance Record/i)).toBeInTheDocument()
  })

  it('sends an officer question, executes a turn, and displays real run status & tool activity', async () => {
    const THREAD_ID = '99999999-9999-4999-8999-999999999999'
    const RUN_ID = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
    const WF_RUN_ID = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'

    vi.mocked(deptAiApi.fetchOfficerAiCapabilities).mockResolvedValue({
      actor_user_id: 'officer-1',
      staff_departments: [
        {
          department_id: DEPT_ID,
          department_name: 'Water Supply',
          source_department_id: 'DEPT-WATER',
          published: true,
          employee_name: 'Water Triage Coordinator',
          purpose: 'Assist Water Supply staff.',
          model_provider: 'google_gemini',
          model_name: 'gemini-2.5-flash',
          scope_mode: 'selected_jurisdictions',
          jurisdictions: [],
          enabled_capabilities: ['grievance_triage'],
          tool_grants: [
            {
              tool_name: 'case.get',
              display_name: 'Get Grievance Record',
              permission_mode: 'allow',
              scope_patterns: [],
              requires_human_approval: false,
            },
          ],
          configured_connections: [],
          approval_requirements: null,
          published_revision_id: '44444444-4444-4444-8444-444444444444',
          published_revision_number: 2,
          published_at: '2026-12-03T10:05:00Z',
          runtime_health: {
            status: 'healthy',
            detail: 'Healthy',
            source: 'persisted_health_check',
            checked_at: '2026-12-03T10:05:00Z',
          },
        },
      ],
    })

    const threadSummary = {
      id: THREAD_ID,
      department_id: DEPT_ID,
      department_name: 'Water Supply',
      title: 'Case GRV-2026-00012',
      grievance_id: null,
      grievance_ref: 'GRV-2026-00012',
      latest_run_status: null,
      created_at: '2026-12-03T10:10:00Z',
      updated_at: '2026-12-03T10:10:00Z',
    } as const

    const completedTurnDetail = {
      thread: { ...threadSummary, latest_run_status: 'completed' as const },
      messages: [
        {
          id: 'm-1',
          thread_id: THREAD_ID,
          run_id: RUN_ID,
          role: 'officer' as const,
          content: 'What is the current status of this grievance?',
          tool_calls_summary: [],
          created_at: '2026-12-03T10:11:00Z',
        },
        {
          id: 'm-2',
          thread_id: THREAD_ID,
          run_id: RUN_ID,
          role: 'assistant' as const,
          content: 'GRV-2026-00012 is IN_PROGRESS with priority HIGH.',
          tool_calls_summary: [
            {
              call_id: 'call-1',
              tool_name: 'case.get',
              arguments_preview: { ref_or_id: 'GRV-2026-00012' },
              allowed: true,
              policy_outcome: 'SUCCEEDED',
              summary: 'Retrieved GRV-2026-00012 (IN_PROGRESS, priority HIGH).',
              output_preview: { canonical_status: 'IN_PROGRESS', priority: 'HIGH' },
            },
          ],
          created_at: '2026-12-03T10:11:03Z',
        },
      ],
      runs: [
        {
          id: RUN_ID,
          thread_id: THREAD_ID,
          department_id: DEPT_ID,
          published_revision_id: '44444444-4444-4444-8444-444444444444',
          published_revision_number: 2,
          workflow_run_id: WF_RUN_ID,
          correlation_id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
          status: 'completed' as const,
          model_provider: 'google_gemini',
          model_name: 'gemini-2.5-flash',
          steps_used: 2,
          tool_calls_used: 1,
          duration_ms: 420,
          error_code: null,
          error_detail: null,
          tool_summary: [
            {
              call_id: 'call-1',
              tool_name: 'case.get',
              arguments_preview: { ref_or_id: 'GRV-2026-00012' },
              allowed: true,
              policy_outcome: 'SUCCEEDED',
              summary: 'Retrieved GRV-2026-00012 (IN_PROGRESS, priority HIGH).',
              output_preview: { canonical_status: 'IN_PROGRESS', priority: 'HIGH' },
            },
          ],
          started_at: '2026-12-03T10:11:00Z',
          completed_at: '2026-12-03T10:11:03Z',
          created_at: '2026-12-03T10:11:00Z',
        },
      ],
      execution_events: [
        {
          seq_id: 1,
          event_type: 'department_ai.run_started',
          occurred_at: '2026-12-03T10:11:00Z',
          safe_payload: { run_id: RUN_ID },
        },
        {
          seq_id: 2,
          event_type: 'department_ai.tool_executed',
          occurred_at: '2026-12-03T10:11:01Z',
          safe_payload: { run_id: RUN_ID, tool_name: 'case.get' },
        },
      ],
    }

    vi.mocked(deptAiApi.fetchOfficerAiThreads)
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([completedTurnDetail.thread])
    vi.mocked(deptAiApi.createOfficerAiThread).mockResolvedValue({ ...threadSummary })
    vi.mocked(deptAiApi.sendOfficerAiMessage).mockResolvedValue({
      thread_id: THREAD_ID,
      run: completedTurnDetail.runs[0],
      officer_message: completedTurnDetail.messages[0],
      assistant_message: completedTurnDetail.messages[1],
      execution_events: completedTurnDetail.execution_events,
    })
    vi.mocked(deptAiApi.fetchOfficerAiThreadDetail).mockResolvedValue(completedTurnDetail)

    render(<OfficerAiCapabilitiesPage />)

    await waitFor(() => {
      expect(screen.getByText(/Consult Water Triage Coordinator/i)).toBeInTheDocument()
    })

    fireEvent.change(screen.getByLabelText(/Grievance Ref/i), {
      target: { value: 'GRV-2026-00012' },
    })
    fireEvent.change(screen.getByLabelText(/Ask department AI employee/i), {
      target: { value: 'What is the current status of this grievance?' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Ask AI Employee/i }))

    await waitFor(() => {
      expect(
        screen.getByText(/GRV-2026-00012 is IN_PROGRESS with priority HIGH\./i),
      ).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: /Activity & Traces/i }))
    expect(screen.getByText('Pinned Rev v2')).toBeInTheDocument()
    expect(screen.getAllByText('Completed').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText(/2 steps · 1 tool call/i)).toBeInTheDocument()
    expect(screen.getByText('department_ai.tool_executed')).toBeInTheDocument()
  })

  it('renders failed run errors honestly without fabricated assistant replies', async () => {
    const THREAD_ID = '77777777-7777-4777-8777-777777777777'
    const RUN_ID = '88888888-8888-4888-8888-888888888888'

    vi.mocked(deptAiApi.fetchOfficerAiCapabilities).mockResolvedValue({
      actor_user_id: 'officer-1',
      staff_departments: [
        {
          department_id: DEPT_ID,
          department_name: 'Water Supply',
          source_department_id: 'DEPT-WATER',
          published: true,
          employee_name: 'Water Triage Coordinator',
          purpose: 'Assist Water Supply staff.',
          model_provider: 'google_gemini',
          model_name: 'gemini-2.5-flash',
          scope_mode: 'department_all',
          jurisdictions: [],
          enabled_capabilities: [],
          tool_grants: [],
          configured_connections: [],
          approval_requirements: null,
          published_revision_id: '44444444-4444-4444-8444-444444444444',
          published_revision_number: 1,
          published_at: '2026-12-03T10:05:00Z',
          runtime_health: {
            status: 'healthy',
            detail: 'Healthy',
            source: 'persisted_health_check',
            checked_at: '2026-12-03T10:05:00Z',
          },
        },
      ],
    })

    const failedThread = {
      id: THREAD_ID,
      department_id: DEPT_ID,
      department_name: 'Water Supply',
      title: 'Timeout Inquiry',
      grievance_id: null,
      grievance_ref: null,
      latest_run_status: 'failed' as const,
      created_at: '2026-12-03T10:10:00Z',
      updated_at: '2026-12-03T10:11:00Z',
    }
    vi.mocked(deptAiApi.fetchOfficerAiThreads).mockResolvedValue([failedThread])
    vi.mocked(deptAiApi.fetchOfficerAiThreadDetail).mockResolvedValue({
      thread: failedThread,
      messages: [
        {
          id: 'm-1',
          thread_id: THREAD_ID,
          run_id: RUN_ID,
          role: 'officer',
          content: 'Check backlog',
          tool_calls_summary: [],
          created_at: '2026-12-03T10:11:00Z',
        },
      ],
      runs: [
        {
          id: RUN_ID,
          thread_id: THREAD_ID,
          department_id: DEPT_ID,
          published_revision_id: '44444444-4444-4444-8444-444444444444',
          published_revision_number: 1,
          workflow_run_id: '66666666-6666-4666-8666-666666666666',
          correlation_id: '55555555-5555-4555-8555-555555555555',
          status: 'failed',
          model_provider: 'google_gemini',
          model_name: 'gemini-2.5-flash',
          steps_used: 1,
          tool_calls_used: 0,
          duration_ms: 30001,
          error_code: 'PROVIDER_TIMEOUT',
          error_detail: 'Model provider timed out after 30s.',
          tool_summary: [],
          started_at: '2026-12-03T10:11:00Z',
          completed_at: '2026-12-03T10:11:30Z',
          created_at: '2026-12-03T10:11:00Z',
        },
      ],
      execution_events: [],
    })

    render(<OfficerAiCapabilitiesPage />)

    await waitFor(() => {
      expect(screen.getByText('PROVIDER_TIMEOUT')).toBeInTheDocument()
    })
    expect(screen.getByText(/Model provider timed out after 30s\./i)).toBeInTheDocument()
  })

  it('displays Resume Run for interrupted resumable runs and completes recovery on click', async () => {
    const THREAD_ID = '77777777-7777-4777-8777-777777777778'
    const RUN_ID = '88888888-8888-4888-8888-888888888889'

    vi.mocked(deptAiApi.fetchOfficerAiCapabilities).mockResolvedValue({
      actor_user_id: 'officer-1',
      staff_departments: [
        {
          department_id: DEPT_ID,
          department_name: 'Water Supply',
          source_department_id: 'DEPT-WATER',
          published: true,
          employee_name: 'Water Triage Coordinator',
          purpose: 'Assist Water Supply staff.',
          model_provider: 'google_gemini',
          model_name: 'gemini-2.5-flash',
          scope_mode: 'department_all',
          jurisdictions: [],
          enabled_capabilities: [],
          tool_grants: [],
          configured_connections: [],
          approval_requirements: null,
          published_revision_id: '44444444-4444-4444-8444-444444444444',
          published_revision_number: 1,
          published_at: '2026-12-03T10:05:00Z',
          runtime_health: {
            status: 'healthy',
            detail: 'Healthy',
            source: 'persisted_health_check',
            checked_at: '2026-12-03T10:05:00Z',
          },
        },
      ],
    })

    const interruptedThread = {
      id: THREAD_ID,
      department_id: DEPT_ID,
      department_name: 'Water Supply',
      title: 'Interrupted Run Session',
      grievance_id: null,
      grievance_ref: null,
      latest_run_status: 'interrupted' as const,
      created_at: '2026-12-03T10:10:00Z',
      updated_at: '2026-12-03T10:11:00Z',
    }
    const interruptedRun = {
      id: RUN_ID,
      thread_id: THREAD_ID,
      department_id: DEPT_ID,
      published_revision_id: '44444444-4444-4444-8444-444444444444',
      published_revision_number: 1,
      workflow_run_id: '66666666-6666-4666-8666-666666666666',
      correlation_id: '55555555-5555-4555-8555-555555555555',
      status: 'interrupted' as const,
      model_provider: 'google_gemini',
      model_name: 'gemini-2.5-flash',
      steps_used: 1,
      tool_calls_used: 1,
      elapsed_active_ms: 410,
      resumable: true,
      duration_ms: null,
      error_code: 'INTERRUPTED_RESUMABLE',
      error_detail: 'Run was interrupted before completion and can resume from checkpoint.',
      tool_summary: [],
      started_at: '2026-12-03T10:11:00Z',
      completed_at: null,
      created_at: '2026-12-03T10:11:00Z',
    }
    const officerMsg = {
      id: 'm-1',
      thread_id: THREAD_ID,
      run_id: RUN_ID,
      role: 'officer' as const,
      content: 'Check backlog',
      tool_calls_summary: [],
      created_at: '2026-12-03T10:11:00Z',
    }
    const assistantMsg = {
      id: 'm-2',
      thread_id: THREAD_ID,
      run_id: RUN_ID,
      role: 'assistant' as const,
      content: 'Resumed run completed cleanly.',
      tool_calls_summary: [],
      created_at: '2026-12-03T10:12:00Z',
    }
    const completedRun = {
      ...interruptedRun,
      status: 'completed' as const,
      resumable: false,
      steps_used: 2,
      duration_ms: 900,
      error_code: null,
      error_detail: null,
      completed_at: '2026-12-03T10:12:00Z',
    }

    vi.mocked(deptAiApi.fetchOfficerAiThreads)
      .mockResolvedValueOnce([interruptedThread])
      .mockResolvedValueOnce([{ ...interruptedThread, latest_run_status: 'completed' }])
    vi.mocked(deptAiApi.fetchOfficerAiThreadDetail)
      .mockResolvedValueOnce({
        thread: interruptedThread,
        messages: [officerMsg],
        runs: [interruptedRun],
        execution_events: [],
      })
      .mockResolvedValueOnce({
        thread: { ...interruptedThread, latest_run_status: 'completed' },
        messages: [officerMsg, assistantMsg],
        runs: [completedRun],
        execution_events: [],
      })
    vi.mocked(deptAiApi.resumeOfficerAiRun).mockResolvedValue({
      thread_id: THREAD_ID,
      run: completedRun,
      officer_message: officerMsg,
      assistant_message: assistantMsg,
      execution_events: [],
    })

    render(<OfficerAiCapabilitiesPage />)

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Resume Run/i })).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: /Resume Run/i }))

    await waitFor(() => {
      expect(screen.getByText('Resumed run completed cleanly.')).toBeInTheDocument()
    })
    expect(deptAiApi.resumeOfficerAiRun).toHaveBeenCalledWith(RUN_ID)
  })

  it('auto-completes 1-click Gmail OAuth callback in AdminAiEmployeesPage and cleans URL', async () => {
    const DEPT_ID = '33333333-3333-4333-8333-333333333333'
    vi.mocked(adminApi.verifyAdminMe).mockResolvedValue({
      is_admin: true,
      user_id: 'admin-1',
      email: 'admin@loksuno.gov.in',
    })
    const connectedMailbox: MailboxConnectionView = {
      id: 'mb-1',
      department_id: DEPT_ID,
      department_code: 'DEPT_WATER',
      department_name: 'Water Supply',
      department_agent_id: null,
      connector_binding_id: null,
      provider: 'gmail_oauth',
      email_address: 'water@nanded.gov.in',
      oauth_scopes: ['https://www.googleapis.com/auth/gmail.readonly'],
      secret_ref: 'vault:gmail-oauth/dept',
      status: 'connected',
      history_id: '101',
      watch_expiration: null,
      watch_resource_id: null,
      last_sync_at: null,
      last_sync_error: null,
      connected_at: '2026-12-09T07:00:00Z',
      revoked_at: null,
      updated_at: '2026-12-09T07:00:00Z',
      oauth_configured: true,
    }

    vi.mocked(deptAiApi.fetchAdminAiCatalog).mockResolvedValue({
      providers: [
        {
          provider_id: 'google_gemini',
          display_name: 'Google Gemini',
          supported_models: ['gemini-2.5-flash'],
          allows_custom_model_id: true,
        },
      ],
      capabilities: [],
      tools: [],
      category_policies: [],
      departments: [
        {
          id: DEPT_ID,
          source_department_id: 'DEPT_WATER',
          department_name: 'Water Supply',
          service_scope: 'Water Supply',
          jurisdiction_type: 'district',
          is_exempt_24x7: false,
          jurisdiction_ids: [],
        },
      ],
      jurisdictions: [],
    })
    vi.mocked(deptAiApi.fetchAiTemplates).mockResolvedValue([])
    vi.mocked(deptAiApi.fetchDepartmentAiEmployees).mockResolvedValue([])
    vi.mocked(deptAiApi.fetchAdminMailboxes).mockResolvedValue([connectedMailbox])
    vi.mocked(deptAiApi.completeDepartmentMailboxOAuthCallback).mockResolvedValue({
      mailbox: connectedMailbox,
      watch_activated: false,
    })

    const expectedRedirect = `${window.location.origin}/admin/ai-employees/gmail/callback`
    window.sessionStorage.setItem(
      'loksuno_gmail_oauth_pending_v1',
      JSON.stringify({
        state: 'lsoauth_test123',
        departmentId: DEPT_ID,
        redirectUri: expectedRedirect,
      }),
    )
    window.history.replaceState(
      {},
      '',
      '/admin/ai-employees/gmail/callback?state=lsoauth_test123&code=auth_code_99',
    )

    render(<AdminAiEmployeesPage />)

    await waitFor(() => {
      expect(
        screen.getByText(/Connected Gmail mailbox water@nanded\.gov\.in\./i),
      ).toBeInTheDocument()
    })
    expect(deptAiApi.completeDepartmentMailboxOAuthCallback).toHaveBeenCalledWith({
      state: 'lsoauth_test123',
      code: 'auth_code_99',
      redirect_uri: expectedRedirect,
    })
    expect(window.location.pathname).toBe('/admin/ai-employees')
    expect(window.location.search).toBe('')
    expect(screen.getAllByText(/water@nanded\.gov\.in/i).length).toBeGreaterThanOrEqual(1)
  })
})
