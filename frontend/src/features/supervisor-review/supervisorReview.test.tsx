import axe from 'axe-core'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import { SupervisorDisputesPanel } from './SupervisorDisputesPanel'
import { SupervisorReviewQueue } from './SupervisorReviewQueue'

function mockSupervisorAuth() {
  setAuthClientForTests({
    signInWithOtp: vi.fn(),
    getSession: vi.fn().mockResolvedValue({
      data: { session: { access_token: 'tok', user: { id: '1', email: 'sup@gov.in' } } },
      error: null,
    }),
    signOut: vi.fn(),
    onAuthStateChange: vi.fn().mockReturnValue({ data: { subscription: { unsubscribe: vi.fn() } } }),
    exchangeCodeForSession: vi.fn(),
    verifyOtp: vi.fn(),
  })
}

describe('O14 SupervisorReviewQueue & SupervisorDisputesPanel', () => {
  afterEach(() => {
    cleanup()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
  })

  it('loads supervisor queue, inspects original grievance + resolution evidence, approves resolution, and passes axe check', async () => {
    mockSupervisorAuth()

    let queueFetchCount = 0
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      const method = (init?.method ?? 'GET').toUpperCase()

      if (url.includes('/api/v1/supervisor/review-queue') && method === 'GET') {
        queueFetchCount += 1
        return new Response(
          JSON.stringify({
            filter_mode: 'pending_review',
            total: queueFetchCount === 1 ? 1 : 0,
            items:
              queueFetchCount === 1
                ? [
                    {
                      id: 'g-14',
                      tracking_ref: 'LS-2026-REV1',
                      title: 'Drainage cover replaced',
                      canonical_status: 'RESOLUTION_PENDING_REVIEW',
                      status_label: 'Resolution Pending Review',
                      priority: 'HIGH',
                      version: 2,
                      department_id: null,
                      department_name: 'Sanitation',
                      taluka_name: 'Nanded',
                      assigned_officer_id: 'off-1',
                      sla_due_at: null,
                      updated_at: '2026-11-30T10:00:00Z',
                    },
                  ]
                : [],
          }),
          { status: 200 },
        )
      }

      if (url.endsWith('/officer/grievances/LS-2026-REV1') && method === 'GET') {
        return new Response(
          JSON.stringify({
            title: 'Drainage cover replaced',
            description: 'Broken storm drain cover near School Lane repaired with precast slab.',
            category_name: 'Drainage',
            department_name: 'Sanitation',
            taluka_name: 'Nanded',
            version: 2,
          }),
          { status: 200 },
        )
      }

      if (url.endsWith('/officer/grievances/LS-2026-REV1/attachments') && method === 'GET') {
        return new Response(JSON.stringify([]), { status: 200 })
      }

      if (url.endsWith('/officer/grievances/LS-2026-REV1/resolution-context') && method === 'GET') {
        return new Response(
          JSON.stringify({
            grievance_id: 'g-14',
            tracking_ref: 'LS-2026-REV1',
            canonical_status: 'RESOLUTION_PENDING_REVIEW',
            active_attempt: null,
            attempts: [
              {
                id: 'att-res-1',
                attempt_number: 1,
                resolution_note: 'Installed heavy-duty RCC drain cover and cleared silt.',
                review_outcome: 'SUBMITTED',
                review_note: null,
                is_citizen_visible: false,
                created_at: '2026-11-30T09:50:00Z',
                finalized_at: '2026-11-30T10:00:00Z',
                evidence: [
                  {
                    id: 'ev-res-1',
                    grievance_id: 'g-14',
                    resolution_attempt_id: 'att-res-1',
                    dispute_id: null,
                    evidence_role: 'RESOLUTION_PROOF',
                    upload_state: 'FINALIZED',
                    original_filename: 'repaired-drain-cover.jpg',
                    verified_mime_type: 'image/jpeg',
                    file_size_bytes: 204800,
                    media_kind: 'IMAGE',
                    image_width: 1200,
                    image_height: 900,
                    is_citizen_visible: false,
                    created_at: '2026-11-30T09:55:00Z',
                  },
                ],
              },
            ],
            dispute_evidence: [],
            capabilities: {
              max_resolution_files_per_attempt: 5,
              max_image_file_size_mb: 10,
              max_dispute_files: 3,
              video: {
                enabled: false,
                gated_reason: 'Video gated.',
                max_file_size_mb: 25,
                max_duration_seconds: 60,
              },
            },
          }),
          { status: 200 },
        )
      }

      if (url.endsWith('/api/v1/supervisor/grievances/LS-2026-REV1/decision') && method === 'POST') {
        return new Response(
          JSON.stringify({
            grievance_id: 'g-14',
            tracking_ref: 'LS-2026-REV1',
            decision: 'APPROVE_RESOLUTION',
            from_status: 'RESOLUTION_PENDING_REVIEW',
            to_status: 'RESOLVED',
            status_label: 'Resolved',
            status_history_id: 'h-14',
            resolved_at: '2026-11-30T11:00:00Z',
            closed_at: null,
            updated_at: '2026-11-30T11:00:00Z',
          }),
          { status: 200 },
        )
      }

      return new Response(JSON.stringify({ detail: 'Not mocked' }), { status: 404 })
    })

    const { container } = render(
      <LocaleProvider isAuthenticated>
        <SupervisorReviewQueue />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('LS-2026-REV1')).toBeTruthy()
    })

    const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } })
    expect(results.violations).toHaveLength(0)

    fireEvent.click(screen.getByRole('button', { name: 'Review case' }))

    await waitFor(() => {
      expect(
        screen.getByText('Broken storm drain cover near School Lane repaired with precast slab.'),
      ).toBeInTheDocument()
      expect(
        screen.getByText('Installed heavy-duty RCC drain cover and cleared silt.'),
      ).toBeInTheDocument()
      expect(screen.getByText(/repaired-drain-cover\.jpg/)).toBeInTheDocument()
    })

    fireEvent.change(screen.getByLabelText(/Decision rationale/), {
      target: { value: 'Inspection report confirmed fix' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Approve resolution' }))

    await waitFor(() => {
      expect(screen.getByRole('status')).toBeTruthy()
    })
  })

  it('displays officer resolution evidence and citizen counter-evidence side by side in SupervisorDisputesPanel', async () => {
    mockSupervisorAuth()

    let disputeFetchCount = 0
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      const method = (init?.method ?? 'GET').toUpperCase()

      if (url.includes('/api/v1/supervisor/disputes') && !url.includes('/decision') && method === 'GET') {
        disputeFetchCount += 1
        return new Response(
          JSON.stringify({
            filter_mode: 'pending',
            total: disputeFetchCount === 1 ? 1 : 0,
            items:
              disputeFetchCount === 1
                ? [
                    {
                      dispute_id: 'disp-101',
                      grievance_id: 'g-22',
                      tracking_ref: 'LS-2026-DISP1',
                      title: 'Streetlight wiring still exposed',
                      canonical_status: 'RESOLVED',
                      status_label: 'Resolved',
                      department_id: 'dept-1',
                      department_name: 'Electrical',
                      taluka_name: 'Nanded',
                      dispute_reason: 'Pole junction box cover was not bolted',
                      supporting_explanation: 'Photographed open wire after officer marked resolved.',
                      review_status: 'PENDING',
                      created_at: '2026-12-10T10:00:00Z',
                      resolution_attempt_id: 'att-22',
                      resolution_evidence: [
                        {
                          id: 'ev-r22',
                          grievance_id: 'g-22',
                          resolution_attempt_id: 'att-22',
                          dispute_id: null,
                          evidence_role: 'RESOLUTION_PROOF',
                          upload_state: 'FINALIZED',
                          original_filename: 'officer-pole-fix.jpg',
                          verified_mime_type: 'image/jpeg',
                          file_size_bytes: 150000,
                          media_kind: 'IMAGE',
                          image_width: 800,
                          image_height: 600,
                          is_citizen_visible: true,
                          created_at: '2026-12-09T12:00:00Z',
                        },
                      ],
                      dispute_evidence: [
                        {
                          id: 'ev-d22',
                          grievance_id: 'g-22',
                          resolution_attempt_id: 'att-22',
                          dispute_id: 'disp-101',
                          evidence_role: 'DISPUTE_COUNTER_PROOF',
                          upload_state: 'FINALIZED',
                          original_filename: 'citizen-open-wire.jpg',
                          verified_mime_type: 'image/jpeg',
                          file_size_bytes: 180000,
                          media_kind: 'IMAGE',
                          image_width: 800,
                          image_height: 600,
                          is_citizen_visible: true,
                          created_at: '2026-12-10T09:58:00Z',
                        },
                      ],
                    },
                  ]
                : [],
          }),
          { status: 200 },
        )
      }

      if (url.endsWith('/decision') && method === 'POST') {
        return new Response(
          JSON.stringify({
            dispute_id: 'disp-101',
            grievance_id: 'g-22',
            tracking_ref: 'LS-2026-DISP1',
            decision: 'ACCEPT_REOPEN',
            review_status: 'ACCEPTED_REOPENED',
            from_status: 'RESOLVED',
            to_status: 'REOPENED',
            status_label: 'Reopened',
            review_decision_note: 'Citizen photo shows exposed junction cover; reopening.',
            reviewed_at: '2026-12-10T11:00:00Z',
          }),
          { status: 200 },
        )
      }

      return new Response(JSON.stringify({ detail: 'Not mocked' }), { status: 404 })
    })

    render(
      <LocaleProvider isAuthenticated>
        <SupervisorDisputesPanel />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText(/LS-2026-DISP1/)).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: /Adjudicate dispute/i }))

    expect(screen.getByText('Original Officer Resolution Evidence')).toBeInTheDocument()
    expect(screen.getByText(/officer-pole-fix\.jpg/)).toBeInTheDocument()
    expect(screen.getByText('Citizen Dispute Counter-Evidence')).toBeInTheDocument()
    expect(screen.getByText(/citizen-open-wire\.jpg/)).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText(/Decision rationale/), {
      target: { value: 'Citizen photo shows exposed junction cover; reopening.' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Accept & reopen grievance/i }))

    await waitFor(() => {
      expect(screen.getByRole('status')).toBeInTheDocument()
    })
  })

  it('clears prior case context and discards stale in-flight response when switching cases', async () => {
    mockSupervisorAuth()

    let resolveCaseADetail!: (res: Response) => void
    const caseADetailPromise = new Promise<Response>((resolve) => {
      resolveCaseADetail = resolve
    })

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      const method = (init?.method ?? 'GET').toUpperCase()

      if (url.includes('/api/v1/supervisor/review-queue') && method === 'GET') {
        return new Response(
          JSON.stringify({
            filter_mode: 'pending_review',
            total: 2,
            items: [
              {
                id: 'g-case-a',
                tracking_ref: 'LS-2026-CASE-A',
                title: 'Case Alpha burst main',
                canonical_status: 'RESOLUTION_PENDING_REVIEW',
                status_label: 'Resolution Pending Review',
                priority: 'HIGH',
                version: 2,
                department_id: null,
                department_name: 'Water Supply',
                taluka_name: 'Nanded',
                assigned_officer_id: 'off-1',
                sla_due_at: null,
                updated_at: '2026-12-10T10:00:00Z',
              },
              {
                id: 'g-case-b',
                tracking_ref: 'LS-2026-CASE-B',
                title: 'Case Beta broken valve chamber',
                canonical_status: 'RESOLUTION_PENDING_REVIEW',
                status_label: 'Resolution Pending Review',
                priority: 'MEDIUM',
                version: 5,
                department_id: null,
                department_name: 'Water Supply',
                taluka_name: 'Nanded',
                assigned_officer_id: 'off-1',
                sla_due_at: null,
                updated_at: '2026-12-10T11:00:00Z',
              },
            ],
          }),
          { status: 200 },
        )
      }

      if (url.endsWith('/officer/grievances/LS-2026-CASE-A') && method === 'GET') {
        return caseADetailPromise
      }
      if (url.endsWith('/officer/grievances/LS-2026-CASE-A/attachments')) {
        return new Response(JSON.stringify([]), { status: 200 })
      }
      if (url.endsWith('/officer/grievances/LS-2026-CASE-A/resolution-context')) {
        return new Response(
          JSON.stringify({
            grievance_id: 'g-case-a',
            tracking_ref: 'LS-2026-CASE-A',
            canonical_status: 'RESOLUTION_PENDING_REVIEW',
            active_attempt: null,
            attempts: [],
            dispute_evidence: [],
            capabilities: {
              max_resolution_files_per_attempt: 5,
              max_image_file_size_mb: 10,
              max_dispute_files: 3,
              video: { enabled: false, gated_reason: 'Gated', max_file_size_mb: 25, max_duration_seconds: 60 },
            },
          }),
          { status: 200 },
        )
      }

      if (url.endsWith('/officer/grievances/LS-2026-CASE-B') && method === 'GET') {
        return new Response(
          JSON.stringify({
            title: 'Case Beta broken valve chamber',
            description: 'Authoritative Case Beta description.',
            category_name: 'Water Supply',
            department_name: 'Water Supply',
            taluka_name: 'Nanded',
            version: 5,
          }),
          { status: 200 },
        )
      }
      if (url.endsWith('/officer/grievances/LS-2026-CASE-B/attachments')) {
        return new Response(JSON.stringify([]), { status: 200 })
      }
      if (url.endsWith('/officer/grievances/LS-2026-CASE-B/resolution-context')) {
        return new Response(
          JSON.stringify({
            grievance_id: 'g-case-b',
            tracking_ref: 'LS-2026-CASE-B',
            canonical_status: 'RESOLUTION_PENDING_REVIEW',
            active_attempt: null,
            attempts: [
              {
                id: 'att-b-1',
                attempt_number: 1,
                resolution_note: 'Case Beta chamber sealed cleanly.',
                review_outcome: 'SUBMITTED',
                review_note: null,
                is_citizen_visible: false,
                created_at: '2026-12-10T10:30:00Z',
                finalized_at: '2026-12-10T10:45:00Z',
                evidence: [],
              },
            ],
            dispute_evidence: [],
            capabilities: {
              max_resolution_files_per_attempt: 5,
              max_image_file_size_mb: 10,
              max_dispute_files: 3,
              video: { enabled: false, gated_reason: 'Gated', max_file_size_mb: 25, max_duration_seconds: 60 },
            },
          }),
          { status: 200 },
        )
      }

      return new Response(JSON.stringify({ detail: 'Not mocked' }), { status: 404 })
    })

    render(
      <LocaleProvider isAuthenticated>
        <SupervisorReviewQueue />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('LS-2026-CASE-A')).toBeInTheDocument()
      expect(screen.getByText('LS-2026-CASE-B')).toBeInTheDocument()
    })

    const reviewButtons = screen.getAllByRole('button', { name: 'Review case' })
    // Click Case A (in-flight detail stays pending), then switch immediately to Case B
    fireEvent.click(reviewButtons[0])
    fireEvent.click(reviewButtons[1])

    await waitFor(() => {
      expect(screen.getByText('Authoritative Case Beta description.')).toBeInTheDocument()
      expect(screen.getByText('Case Beta chamber sealed cleanly.')).toBeInTheDocument()
    })

    // Resolve delayed Case A response after Case B is already loaded
    resolveCaseADetail(
      new Response(
        JSON.stringify({
          title: 'Stale Case Alpha Title',
          description: 'Stale Case Alpha description that must NOT overwrite Case Beta.',
          category_name: 'Water Supply',
          department_name: 'Water Supply',
          taluka_name: 'Nanded',
          version: 2,
        }),
        { status: 200 },
      ),
    )

    await waitFor(() => {
      expect(screen.getByText('Authoritative Case Beta description.')).toBeInTheDocument()
      expect(
        screen.queryByText('Stale Case Alpha description that must NOT overwrite Case Beta.'),
      ).not.toBeInTheDocument()
      expect(screen.getByText('Version v5')).toBeInTheDocument()
    })
  })
})
