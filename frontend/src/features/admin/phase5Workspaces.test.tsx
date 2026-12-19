import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../../App'
import { navigateSpa } from '../ai-support/tourEngine'
import { AdminAiEmployeesPage } from '../department-ai/AdminAiEmployeesPage'
import { AdminDepartmentsPage } from '../department-ai/AdminDepartmentsPage'
import * as deptAiApi from '../department-ai/api'
import * as accessApi from '../access-hierarchy/api'
import * as notificationsApi from '../notifications/api'
import * as retentionApi from '../retention-policies/api'
import * as adminApi from '../../services/adminApi'
import { setAuthClientForTests } from '../../services/authService'
import { LokSunoApiError } from '../../services/loksunoApi'
import { AdminGovernancePage } from './AdminGovernancePage'
import { AdminOperationsPage } from './AdminOperationsPage'
import { AdminPeoplePage } from './AdminPeoplePage'

vi.mock('../../services/adminApi')
vi.mock('../department-ai/api')
vi.mock('../access-hierarchy/api')
vi.mock('../retention-policies/api')
vi.mock('../notifications/api')

const DEPT_WATER_ID = '11111111-1111-4111-8111-111111111111'
const DEPT_ROADS_ID = '33333333-3333-4333-8333-333333333333'
const JUR_NANDED_ID = '22222222-2222-4222-8222-222222222222'
const ADMIN_USER_ID = 'admin-0001'
const CITIZEN_USER_ID = 'user-0042'

function seedAuthorizedAdmin() {
  vi.mocked(adminApi.verifyAdminMe).mockResolvedValue({
    is_admin: true,
    user_id: ADMIN_USER_ID,
    email: 'platform.admin@loksuno.gov.in',
  })
}

function seedCatalog() {
  vi.mocked(deptAiApi.fetchAdminAiCatalog).mockResolvedValue({
    providers: [
      {
        provider_id: 'google_gemini',
        display_name: 'Google Gemini',
        supported_models: ['gemini-2.5-flash', 'gemini-2.5-pro'],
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
      {
        tool_name: 'case.update_status',
        display_name: 'Propose Status Update',
        category: 'propose',
        risk_tier: 'high',
        requires_human_approval: true,
        supports_scope_patterns: false,
        description: 'Request status update',
      },
    ],
    departments: [
      {
        id: DEPT_WATER_ID,
        source_department_id: 'D002',
        department_name: 'Water Supply Department',
        service_scope: 'Water supply pipelines and contamination',
        jurisdiction_type: 'TALUKA',
        is_exempt_24x7: true,
        jurisdiction_ids: [JUR_NANDED_ID],
      },
      {
        id: DEPT_ROADS_ID,
        source_department_id: 'D001',
        department_name: 'Roads & Bridges',
        service_scope: 'Municipal roads and potholes',
        jurisdiction_type: 'TALUKA',
        is_exempt_24x7: false,
        jurisdiction_ids: [JUR_NANDED_ID],
      },
    ],
    jurisdictions: [
      {
        id: JUR_NANDED_ID,
        jurisdiction_code: 'NANDED',
        name: 'Nanded',
        jurisdiction_level: 'TALUKA',
      },
    ],
    category_policies: [
      {
        category_id: 'WATER_LEAK',
        category_name: 'Pipeline Leak',
        responsible_department_id: DEPT_WATER_ID,
        sensitive: false,
        auto_resolution_allowed: false,
      },
    ],
  })
  vi.mocked(deptAiApi.fetchAiTemplates).mockResolvedValue([])
  vi.mocked(deptAiApi.fetchDepartmentAiEmployees).mockResolvedValue([])
}

function buildEmptyOpsResponse() {
  return {
    scope: 'platform_admin' as const,
    providers: [],
    queue_health: {
      pending_jobs: 0,
      leased_jobs: 0,
      stale_leased_jobs: 0,
      failed_jobs: 0,
      dead_letter_jobs: 0,
      completed_jobs: 0,
      status: 'healthy' as const,
    },
    knowledge_health: {
      total_sources: 0,
      indexed_sources: 0,
      stale_sources: 0,
      failed_sources: 0,
      revoked_sources: 0,
      status: 'empty' as const,
    },
    connector_health: {
      total_connectors: 0,
      verified_connectors: 0,
      failed_connectors: 0,
      unverified_connectors: 0,
      mailboxes_connected: 0,
      mailboxes_error: 0,
    },
    employees: [],
    failed_or_dead_letter_jobs: [],
    active_or_blocked_runs: [],
    pending_approvals_count: 0,
    recent_audit_events: [],
  }
}

describe('Phase 5 Administration Workspaces', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    window.history.replaceState({}, '', '/admin')
    setAuthClientForTests({
      signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
      getSession: vi.fn().mockResolvedValue({
        data: {
          session: {
            user: { id: ADMIN_USER_ID, email: 'platform.admin@loksuno.gov.in' },
          },
        },
        error: null,
      }),
      signOut: vi.fn().mockResolvedValue({ error: null }),
      onAuthStateChange: vi.fn().mockReturnValue({
        data: { subscription: { unsubscribe: vi.fn() } },
      }),
      exchangeCodeForSession: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
      verifyOtp: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
      updateUser: vi.fn().mockResolvedValue({ data: { user: null }, error: null }),
    })
  })

  afterEach(() => {
    cleanup()
    setAuthClientForTests(null)
    window.history.replaceState({}, '', '/')
  })

  it('renders /admin/operations Overview with honest worker heartbeat and zero broken officer links', async () => {
    seedAuthorizedAdmin()
    vi.mocked(deptAiApi.fetchAdminOperations).mockResolvedValue({
      ...buildEmptyOpsResponse(),
      providers: [
        {
          provider_id: 'google_gemini',
          configured: false,
          model_name: null,
          status: 'unconfigured',
          detail: 'GEMINI_API_KEY not configured',
        },
      ],
      queue_health: {
        pending_jobs: 1,
        leased_jobs: 0,
        stale_leased_jobs: 0,
        failed_jobs: 2,
        dead_letter_jobs: 1,
        completed_jobs: 4,
        status: 'degraded',
      },
      pending_approvals_count: 3,
      failed_or_dead_letter_jobs: [
        {
          id: 'job-dlq-1',
          job_type: 'EMAIL_TRIAGE',
          grievance_id: 'g-999',
          tracking_ref: 'LS-2026-00999',
          department_id: DEPT_WATER_ID,
          department_name: 'Water Supply Department',
          status: 'DEAD_LETTER',
          attempt_count: 3,
          last_error_code: 'SMTP_TIMEOUT',
          lease_until: null,
          is_stale_lease: false,
          updated_at: '2026-12-12T10:00:00Z',
        },
      ],
    })
    vi.mocked(notificationsApi.fetchOutboxList).mockResolvedValue({
      items: [],
      total: 0,
      storage_mode: 'persisted',
    })

    render(<AdminOperationsPage />)

    expect(await screen.findByRole('heading', { level: 1, name: /^Operations$/i })).toBeInTheDocument()
    expect(await screen.findByText(/EMAIL_TRIAGE/i)).toBeInTheDocument()
    expect(screen.getByText('Unknown (no heartbeat telemetry)')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /LS-2026-00999/i })).not.toBeInTheDocument()
    expect(document.querySelector('a[href*="/officer"]')).toBeNull()
  })

  it('renders People directory, opens Member Detail separating Admin vs Staff scope, and executes debounced search + PROMOTE confirmation', async () => {
    seedAuthorizedAdmin()
    vi.mocked(adminApi.fetchAdminSummary).mockResolvedValue({
      total_users: 42,
      total_officers: 5,
      active_officers: 4,
    })
    vi.mocked(adminApi.fetchAdminOptions).mockResolvedValue({
      departments: [
        {
          id: DEPT_WATER_ID,
          source_department_id: 'D002',
          department_name: 'Water Supply Department',
        },
      ],
      jurisdictions: [
        {
          id: JUR_NANDED_ID,
          jurisdiction_code: 'NANDED',
          name: 'Nanded',
          jurisdiction_level: 'TALUKA',
        },
      ],
    })
    vi.mocked(adminApi.fetchAdminUsers).mockImplementation(async (params) => {
      if (params?.search === 'latepage') {
        return {
          items: [
            {
              user_id: 'user-late-99',
              display_name: 'Late Page Citizen',
              email: 'latepage@example.com',
              user_type: 'Citizen',
              status: 'Active',
              assignment_id: null,
              department_id: null,
              department_name: null,
              jurisdiction_id: null,
              jurisdiction_name: null,
              created_at: '2026-12-01T00:00:00Z',
            },
          ],
          total: 1,
          limit: 20,
          offset: 0,
        }
      }
      return {
        items: [
          {
            user_id: ADMIN_USER_ID,
            display_name: 'Platform Admin',
            email: 'platform.admin@loksuno.gov.in',
            user_type: 'Admin',
            status: 'Active',
            assignment_id: null,
            department_id: null,
            department_name: null,
            jurisdiction_id: null,
            jurisdiction_name: null,
            created_at: '2026-12-01T00:00:00Z',
          },
          {
            user_id: CITIZEN_USER_ID,
            display_name: 'Asha Deshmukh',
            email: 'asha@example.com',
            user_type: 'Officer',
            status: 'Active',
            assignment_id: 'assign-42',
            department_id: DEPT_WATER_ID,
            department_name: 'Water Supply Department',
            jurisdiction_id: JUR_NANDED_ID,
            jurisdiction_name: 'Nanded',
            created_at: '2026-12-02T00:00:00Z',
          },
        ],
        total: 42,
        limit: 20,
        offset: 0,
      }
    })
    vi.mocked(accessApi.provisionStaffRole).mockResolvedValue({
      provisioning_id: 'prov-1',
      target_user_id: CITIZEN_USER_ID,
      new_role: 'supervisor',
      action: 'PROMOTE',
      audit_storage_mode: 'persisted',
    })

    const { rerender } = render(<AdminPeoplePage />)

    expect(await screen.findByText('Asha Deshmukh')).toBeInTheDocument()
    expect(screen.getByText('Platform Admin')).toBeInTheDocument()

    // Open Add Officer modal and test debounced server-side user picker finding page-2+ account
    fireEvent.click(screen.getByRole('button', { name: /\+ Add Officer/i }))
    const dialog = await screen.findByRole('dialog', { name: /Appoint Officer/i })
    const pickerInput = within(dialog).getByLabelText(/Filter eligible accounts by name or email/i)
    fireEvent.change(pickerInput, { target: { value: 'latepage' } })

    await waitFor(() => {
      expect(adminApi.fetchAdminUsers).toHaveBeenCalledWith(
        expect.objectContaining({ search: 'latepage' }),
      )
    })
    expect(await within(dialog).findByText(/Late Page Citizen/i)).toBeInTheDocument()
    fireEvent.click(within(dialog).getByRole('button', { name: /Close dialog/i }))

    // Inspect unassigned Admin in detail drawer: zero self-escalation and zero grievance links
    rerender(<AdminPeoplePage selectedMemberKey={ADMIN_USER_ID} />)
    expect(
      await screen.findByText(/does not automatically grant operational grievance-case access/i),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/cannot modify your own role or escalate privileges/i),
    ).toBeInTheDocument()
    expect(document.querySelector('a[href*="/officer"]')).toBeNull()

    // Inspect Officer in detail drawer & execute verified PROMOTE workflow with ConfirmDialog
    rerender(<AdminPeoplePage selectedMemberKey={CITIZEN_USER_ID} />)
    fireEvent.change(await screen.findByLabelText(/Operation/i), { target: { value: 'PROMOTE' } })
    fireEvent.change(screen.getByLabelText(/Target Role/i), { target: { value: 'supervisor' } })
    fireEvent.change(screen.getByLabelText(/^Department/i), { target: { value: DEPT_WATER_ID } })
    fireEvent.change(screen.getByLabelText(/Audit Reason/i), {
      target: { value: 'Zone supervisor promotion' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Review Provisioning Change/i }))

    const confirmDialog = await screen.findByRole('dialog', {
      name: /Confirm Staff Provisioning Change/i,
    })
    fireEvent.click(within(confirmDialog).getByRole('button', { name: /Confirm PROMOTE/i }))

    await waitFor(() => {
      expect(accessApi.provisionStaffRole).toHaveBeenCalledWith(
        expect.objectContaining({
          target_user_id: CITIZEN_USER_ID,
          action: 'PROMOTE',
          assigned_role: 'supervisor',
          department_id: DEPT_WATER_ID,
        }),
      )
    })
    // Deep-link cold mount /admin/people/:memberKey must resolve without stuck loading spinner even when directory completes mid-lookup
    cleanup()
    let resolveDelayedLookup!: (v: Awaited<ReturnType<typeof adminApi.fetchAdminUsers>>) => void
    vi.mocked(adminApi.fetchAdminUsers).mockImplementation((params) => {
      if (params?.limit === 100) {
        return new Promise((res) => {
          resolveDelayedLookup = res
        })
      }
      return Promise.resolve({
        items: [
          {
            user_id: ADMIN_USER_ID,
            display_name: 'Platform Admin',
            email: 'platform.admin@loksuno.gov.in',
            user_type: 'Admin',
            status: 'Active',
            assignment_id: null,
            department_id: null,
            department_name: null,
            jurisdiction_id: null,
            jurisdiction_name: null,
            created_at: '2026-12-01T00:00:00Z',
          },
        ],
        total: 1,
        limit: 20,
        offset: 0,
      })
    })
    render(<AdminPeoplePage selectedMemberKey={ADMIN_USER_ID} />)
    expect(
      await screen.findByText(/does not automatically grant operational grievance-case access/i),
    ).toBeInTheDocument()
    resolveDelayedLookup?.({ items: [], total: 0, limit: 100, offset: 0 })
  })

  it('renders readable mobile People directory cards with full metadata below md breakpoint', async () => {
    seedAuthorizedAdmin()
    vi.mocked(adminApi.fetchAdminSummary).mockResolvedValue({
      total_users: 1,
      total_officers: 1,
      active_officers: 1,
    })
    vi.mocked(adminApi.fetchAdminOptions).mockResolvedValue({
      departments: [],
      jurisdictions: [],
    })
    vi.mocked(adminApi.fetchAdminUsers).mockResolvedValue({
      items: [
        {
          user_id: CITIZEN_USER_ID,
          display_name: 'Asha Deshmukh',
          email: 'asha@example.com',
          user_type: 'Officer',
          status: 'Active',
          assignment_id: 'assign-42',
          department_id: DEPT_WATER_ID,
          department_name: 'Water Supply Department',
          jurisdiction_id: JUR_NANDED_ID,
          jurisdiction_name: 'Nanded',
          created_at: '2026-12-02T00:00:00Z',
        },
      ],
      total: 1,
      limit: 20,
      offset: 0,
    })

    const origMatchMedia = window.matchMedia
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: query.includes('max-width: 767px'),
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }))

    try {
      render(<AdminPeoplePage />)
      const mobileList = await screen.findByRole('list', {
        name: /People directory mobile cards/i,
      })
      expect(within(mobileList).getByText('Asha Deshmukh')).toBeInTheDocument()
      expect(within(mobileList).getByText('asha@example.com')).toBeInTheDocument()
      expect(within(mobileList).getByText(/Dept: Water Supply Department/i)).toBeInTheDocument()
      expect(within(mobileList).getByText(/Jurisdiction: Nanded/i)).toBeInTheDocument()
    } finally {
      window.matchMedia = origMatchMedia
    }
  })

  it('renders /admin/departments directory and progressive disclosure + dirty guard in AI Employee Studio', async () => {
    seedAuthorizedAdmin()
    seedCatalog()

    render(<AdminDepartmentsPage />)
    expect(await screen.findByText('Water Supply Department')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /\+ New department/i }))
    expect(await screen.findByRole('dialog', { name: /New Department/i })).toBeInTheDocument()

    cleanup()

    render(
      <AdminAiEmployeesPage
        departmentKey="D002"
        initialSection="capabilities"
        employeeStudioMode={true}
      />,
    )

    expect(await screen.findByText(/Enabled Capabilities/i)).toBeInTheDocument()

    // Progressive disclosure hides non-selected section until switched
    expect(screen.queryByLabelText(/Department system instructions/i)).not.toBeInTheDocument()

    // Modify system instructions > 80 chars and tool permission -> triggers untruncated Before/After diff + dirty guard
    fireEvent.click(screen.getByRole('button', { name: /^Instructions$/i }))
    const longInstructionText =
      'Follow strict statutory SLA escalation triage steps for every water contamination complaint without truncating audit notes.'
    fireEvent.change(screen.getByLabelText(/Department system instructions/i), {
      target: { value: longInstructionText },
    })
    fireEvent.click(screen.getByRole('button', { name: /Capabilities & tools/i }))
    fireEvent.click(screen.getAllByRole('button', { name: /^Deny$/i })[0])
    expect(screen.getByText(/unsaved AI employee draft changes/i)).toBeInTheDocument()

    // Switch to Scope & safety -> verify immutable safety locks
    fireEvent.click(screen.getByRole('button', { name: /Scope & safety/i }))
    expect(await screen.findByText(/Immutable Platform Policy Locks/i)).toBeInTheDocument()
    expect(screen.getByText('EMAIL_SEND_DISABLED')).toBeInTheDocument()
    expect(screen.getByText('AUTO_REJECT_FORBIDDEN')).toBeInTheDocument()
    expect(screen.getByText('SENSITIVE_AUTO_CLOSE_FORBIDDEN')).toBeInTheDocument()

    // Switch to Preview & Publish to verify full untruncated diff preview
    fireEvent.click(screen.getByRole('button', { name: /Preview & Publish/i }))
    expect(await screen.findByText(/Before \/ After Draft Changes/i)).toBeInTheDocument()
    expect(screen.getByText(/changed field\(s\)/i)).toBeInTheDocument()
    expect(screen.getByText(longInstructionText)).toBeInTheDocument()

    // Trying to navigate away while dirty prompts Discard confirmation
    fireEvent.click(screen.getByRole('button', { name: /All departments/i }))
    expect(
      await screen.findByRole('dialog', { name: /Discard Unsaved Draft Changes\?/i }),
    ).toBeInTheDocument()
  })

  it('renders /admin/governance Permissions, Data Retention (honest DB soft-delete & cleanup), Legal Holds, Suppressions, and honest 503 errors', async () => {
    seedAuthorizedAdmin()
    vi.mocked(accessApi.fetchPermissionMatrix).mockResolvedValue({
      tiers: [
        {
          role: 'officer',
          tier_level: 2,
          display_title: 'Department Officer',
          permissions: [
            {
              permission_code: 'grievance:view_dept',
              description: 'Read department cases',
              category: 'grievance',
            },
          ],
        },
      ],
      total_permissions: 1,
    })
    vi.mocked(retentionApi.fetchRetentionPolicies).mockResolvedValue({
      policies: [
        {
          data_category: 'EVIDENCE_ATTACHMENTS',
          retention_days: 365,
          retention_years_approx: 1.0,
          action_on_expiry: 'SOFT_DELETE',
          is_active: true,
          legal_basis: 'IT Act & DPDP Retention Guideline',
        },
      ],
      active_holds_count: 1,
    })
    vi.mocked(retentionApi.triggerStagedEvidenceCleanup).mockResolvedValue({
      cleaned_count: 2,
      skipped_hold_count: 1,
      storage_errors: 0,
    })
    vi.mocked(retentionApi.simulateRetentionRun).mockResolvedValue({
      data_category: 'EVIDENCE_ATTACHMENTS',
      retention_days: 365,
      items_evaluated: 12,
      items_eligible_for_archival: 4,
      items_protected_by_hold: 2,
      simulation_timestamp: '2026-12-12T08:00:00Z',
    })
    vi.mocked(retentionApi.executeRetentionRun).mockResolvedValue({
      execution_id: 'exec-ret-1',
      data_category: 'EVIDENCE_ATTACHMENTS',
      items_archived: 4,
      items_held: 2,
      audit_storage_mode: 'persisted',
    })
    vi.mocked(retentionApi.fetchLegalHolds).mockResolvedValue({
      items: [
        {
          id: 'hold-1',
          grievance_id: '12345678-1234-4123-8123-1234567890ab',
          tracking_ref: 'LS-2026-00012',
          attachment_id: null,
          hold_reason: 'Court litigation hold',
          placed_by_user_id: ADMIN_USER_ID,
          is_active: true,
          created_at: '2026-12-10T00:00:00Z',
          released_at: null,
        },
      ],
      total: 1,
    })
    vi.mocked(retentionApi.placeLegalHold).mockResolvedValue({
      hold_id: 'hold-1',
      grievance_id: '12345678-1234-4123-8123-1234567890ab',
      is_active: false,
      storage_mode: 'persisted',
    })
    vi.mocked(notificationsApi.fetchSuppressions).mockResolvedValue({
      items: [
        {
          email: 'bounced@example.com',
          reason: 'Hard bounce reported by SMTP',
          created_at: '2026-12-11T00:00:00Z',
        },
      ],
      total: 1,
      storage_mode: 'persisted',
    })
    vi.mocked(notificationsApi.addSuppression).mockResolvedValue({
      email: 'optout@example.com',
      reason: 'User opt-out',
      is_suppressed: true,
      storage_mode: 'persisted',
    })

    render(<AdminGovernancePage initialView="permissions" />)
    expect(await screen.findByTestId('access-hierarchy-matrix')).toBeInTheDocument()

    // Retention view: verifies honest DB soft-delete disclaimer, simulate + confirm execute & staged cleanup
    fireEvent.click(screen.getByRole('radio', { name: /^Data retention$/i }))
    expect(
      await screen.findByText(/does not permanently purge Supabase Storage binaries/i),
    ).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Simulate \(Dry-Run\)/i }))
    expect(await screen.findByText(/Eligible for DB Soft-Delete/i)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Execute Archival/i }))
    const execDialog = await screen.findByRole('dialog', {
      name: /Confirm Attachment Soft-Delete Retention/i,
    })
    fireEvent.click(within(execDialog).getByRole('button', { name: /Confirm Soft-Delete/i }))
    await waitFor(() => {
      expect(retentionApi.executeRetentionRun).toHaveBeenCalledWith({
        data_category: 'EVIDENCE_ATTACHMENTS',
      })
    })

    fireEvent.click(screen.getByRole('button', { name: /Run Staged Upload Cleanup/i }))
    const sweepDialog = await screen.findByRole('dialog', {
      name: /Run Expired Staged Evidence Cleanup/i,
    })
    fireEvent.click(within(sweepDialog).getByRole('button', { name: /Run Sweep/i }))
    await waitFor(() => {
      expect(retentionApi.triggerStagedEvidenceCleanup).toHaveBeenCalledTimes(1)
    })

    // Legal holds view: persisted list, placement, + specific hold_id Release confirmation
    fireEvent.click(screen.getByRole('radio', { name: /^Legal holds$/i }))
    expect(await screen.findByText('LS-2026-00012')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText(/Grievance UUID/i), {
      target: { value: '99999999-1234-4123-8123-1234567890ab' },
    })
    fireEvent.change(screen.getByLabelText(/Hold Reason/i), {
      target: { value: 'Vigilance inquiry audit hold' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Place Legal Hold/i }))
    await waitFor(() => {
      expect(retentionApi.placeLegalHold).toHaveBeenCalledWith(
        expect.objectContaining({
          grievance_id: '99999999-1234-4123-8123-1234567890ab',
          is_active: true,
        }),
      )
    })

    fireEvent.click(screen.getByRole('button', { name: /Release hold/i }))
    const releaseDialog = await screen.findByRole('dialog', { name: /Release Legal Hold/i })
    fireEvent.click(within(releaseDialog).getByRole('button', { name: /Confirm Release/i }))
    await waitFor(() => {
      expect(retentionApi.placeLegalHold).toHaveBeenCalledWith(
        expect.objectContaining({ hold_id: 'hold-1', is_active: false }),
      )
    })

    // Notification suppressions view: honest failure banner on 503 + clean add
    vi.mocked(notificationsApi.fetchSuppressions).mockRejectedValueOnce(
      new LokSunoApiError(503, 'Governance schema missing'),
    )
    fireEvent.click(screen.getByRole('radio', { name: /^Notification suppressions$/i }))
    expect(await screen.findByText(/Governance schema missing/i)).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText(/Recipient Email/i), {
      target: { value: 'optout@example.com' },
    })
    fireEvent.change(screen.getByLabelText(/^Reason/i), {
      target: { value: 'User opt-out' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Register Suppression/i }))
    await waitFor(() => {
      expect(notificationsApi.addSuppression).toHaveBeenCalledWith({
        email: 'optout@example.com',
        reason: 'User opt-out',
      })
    })
  })

  it('routes canonical /admin/* paths and legacy ?tab= compatibility cleanly in App.tsx', async () => {
    seedAuthorizedAdmin()
    seedCatalog()
    vi.mocked(deptAiApi.fetchAdminOperations).mockResolvedValue(buildEmptyOpsResponse())
    vi.mocked(notificationsApi.fetchOutboxList).mockResolvedValue({
      items: [],
      total: 0,
      storage_mode: 'persisted',
    })
    vi.mocked(retentionApi.fetchRetentionPolicies).mockResolvedValue({
      policies: [],
      active_holds_count: 0,
    })

    // Default /admin opens Operations -> Overview (not executions)
    window.history.replaceState({}, '', '/admin')
    render(<App />)
    expect(await screen.findByRole('heading', { level: 1, name: /^Operations$/i })).toBeInTheDocument()
    expect(await screen.findByText('Unknown (no heartbeat telemetry)')).toBeInTheDocument()

    // Legacy ?tab=retention_p8 opens Governance -> Data retention
    navigateSpa('/admin?tab=retention_p8')
    expect(await screen.findByRole('heading', { level: 1, name: /^Governance$/i })).toBeInTheDocument()

    // Canonical /admin/settings opens Administrator Settings
    navigateSpa('/admin/settings')
    expect(
      await screen.findByRole('heading', { level: 1, name: /^Administrator Settings$/i }),
    ).toBeInTheDocument()

    // Preserved Gmail callback route mounts AdminAiEmployeesPage
    navigateSpa('/admin/ai-employees/gmail/callback')
    expect(
      await screen.findByRole('heading', { level: 1, name: /Water Supply Department|Department AI Studio/i }),
    ).toBeInTheDocument()
  })
})
