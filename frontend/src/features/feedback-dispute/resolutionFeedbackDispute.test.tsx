import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import type { GrievanceDetail, ResolutionFeedbackOverviewResponse } from '../../types/citizen'
import { GrievanceDetailScreen } from '../citizen-portal/GrievanceDetailScreen'

function buildSampleGrievance(status: 'IN_PROGRESS' | 'RESOLVED'): GrievanceDetail {
  return {
    id: '00000000-0000-4000-8000-000000009101',
    tracking_ref: 'LS-2026-RES0001',
    title: 'Main water pipe leakage in Ward 4',
    description: 'Pipe near school gate needs urgent repair.',
    category_id: 'C003',
    category_name: 'Water Supply',
    subcategory: 'Pipeline leakage',
    department_name: 'Water Supply Department',
    taluka_name: 'Nanded',
    locality: 'Shivaji Nagar',
    canonical_status: status,
    status_label: status === 'RESOLVED' ? 'Resolved' : 'In Progress',
    priority: 'HIGH',
    is_sensitive: false,
    identity_hiding: false,
    sla_days: 3,
    sla_due_at: '2026-12-03T10:00:00Z',
    created_at: '2026-11-28T10:00:00Z',
    updated_at: '2026-11-29T10:00:00Z',
    status_history: [
      {
        id: 'hist-1',
        from_status: null,
        to_status: 'SUBMITTED',
        to_status_label: 'Submitted',
        actor_kind: 'citizen',
        reason_code: 'CITIZEN_SUBMITTED',
        safe_note: 'Grievance submitted via LokSuno citizen portal.',
        created_at: '2026-11-28T10:00:00Z',
      },
    ],
  }
}

function mockAuthenticatedSession() {
  setAuthClientForTests({
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-access-token',
          user: {
            id: '00000000-0000-4000-8000-000000000101',
            email: 'citizen.c9@example.org',
          },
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
  })
}

describe('LokSuno C9 Resolution Feedback & Dispute UI', () => {
  afterEach(() => {
    cleanup()
    window.localStorage.clear()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
  })

  it('submits validated feedback, raises pending dispute without mutating status, and passes axe audit', async () => {
    mockAuthenticatedSession()

    const initialOverview: ResolutionFeedbackOverviewResponse = {
      grievance_id: '00000000-0000-4000-8000-000000009101',
      tracking_ref: 'LS-2026-RES0001',
      canonical_status: 'RESOLVED',
      eligible_for_feedback: true,
      eligible_for_dispute: true,
      feedback: null,
      disputes: [],
      has_active_dispute: false,
      o3_integration_status: 'PENDING_O3_ENGINE',
    }

    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      const method = (init?.method ?? 'GET').toUpperCase()

      if (url.endsWith('/resolution-feedback') && method === 'GET') {
        return new Response(JSON.stringify(initialOverview), { status: 200 })
      }
      if (url.endsWith('/resolution-feedback') && method === 'POST') {
        const body = JSON.parse(String(init?.body)) as {
          rating: number
          resolution_confirmed: boolean
          feedback_comment: string
        }
        return new Response(
          JSON.stringify({
            id: 'fb-1',
            grievance_id: initialOverview.grievance_id,
            grievance_status_at_submission: 'RESOLVED',
            rating: body.rating,
            resolution_confirmed: body.resolution_confirmed,
            feedback_comment: body.feedback_comment,
            created_at: '2026-11-29T12:00:00Z',
          }),
          { status: 201 },
        )
      }
      if (url.endsWith('/disputes') && method === 'POST') {
        const body = JSON.parse(String(init?.body)) as {
          dispute_reason: string
          supporting_explanation: string | null
        }
        return new Response(
          JSON.stringify({
            id: 'disp-1',
            grievance_id: initialOverview.grievance_id,
            tracking_ref: initialOverview.tracking_ref,
            dispute_reason: body.dispute_reason,
            supporting_explanation: body.supporting_explanation,
            grievance_status_at_dispute: 'RESOLVED',
            review_status: 'PENDING',
            related_status_history_id: null,
            review_decision_note: null,
            reviewed_at: null,
            created_at: '2026-11-29T12:05:00Z',
            o3_transition_applied: false,
          }),
          { status: 201 },
        )
      }
      return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404 })
    })

    const { container } = render(
      <LocaleProvider>
        <GrievanceDetailScreen
          detail={buildSampleGrievance('RESOLVED')}
          isLoading={false}
          errorMessage={null}
          justSubmitted={false}
          showResolutionFeedback={true}
          onBack={vi.fn()}
          onRetry={vi.fn()}
        />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Submit Feedback' })).toBeInTheDocument()
    })

    // Neither resolution confirmation radio may be preselected by default
    const resolvedYes = screen.getByRole('radio', { name: 'Yes, problem resolved' }) as HTMLInputElement
    const resolvedNo = screen.getByRole('radio', {
      name: 'No, problem remains unresolved',
    }) as HTMLInputElement
    expect(resolvedYes.checked).toBe(false)
    expect(resolvedNo.checked).toBe(false)

    // Validation rejects missing rating, omitted resolution confirmation, & empty comment
    fireEvent.click(screen.getByRole('button', { name: 'Submit Feedback' }))
    expect(
      screen.getByText('Please select a satisfaction rating from 1 to 5.'),
    ).toBeInTheDocument()

    fireEvent.click(screen.getByRole('radio', { name: '4 out of 5' }))
    fireEvent.click(screen.getByRole('button', { name: 'Submit Feedback' }))
    expect(
      screen.getByText('Please enter brief written feedback before submitting.'),
    ).toBeInTheDocument()

    // Comment filled without selecting confirmation radio must still reject
    fireEvent.change(screen.getByLabelText('Written feedback'), {
      target: { value: 'Valve pressure is still too low.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Submit Feedback' }))
    expect(
      screen.getByText('Please select whether the underlying issue has been resolved.'),
    ).toBeInTheDocument()

    // Select unresolved + submit valid feedback
    fireEvent.click(resolvedNo)
    fireEvent.click(screen.getByRole('button', { name: 'Submit Feedback' }))

    await waitFor(() => {
      expect(screen.getByText('Your satisfaction feedback has been recorded.')).toBeInTheDocument()
    })
    expect(screen.getByText('Rating: 4 / 5')).toBeInTheDocument()
    expect(screen.getByText('Valve pressure is still too low.')).toBeInTheDocument()

    // Open dispute form, validate short reason, submit pending dispute
    fireEvent.click(screen.getByRole('button', { name: 'Dispute this resolution' }))
    fireEvent.click(screen.getByRole('button', { name: 'Submit Dispute Request' }))
    expect(
      screen.getByText('Please provide a dispute reason of at least 3 characters.'),
    ).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Dispute reason'), {
      target: { value: 'Leak resumed near main junction' },
    })
    fireEvent.change(screen.getByLabelText('Supporting explanation (optional)'), {
      target: { value: 'Observed standing water on morning of Nov 29.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Submit Dispute Request' }))

    await waitFor(() => {
      expect(screen.getByText('Pending review')).toBeInTheDocument()
    })
    expect(screen.getByText('Awaiting officer review workflow')).toBeInTheDocument()
    expect(screen.getByText('Leak resumed near main junction')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalled()

    const results = await axe.run(container, {
      rules: { 'color-contrast': { enabled: false } },
    })
    expect(results.violations).toEqual([])
  })

  it('shows localized Marathi notice when grievance status is ineligible', async () => {
    mockAuthenticatedSession()

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url
      if (!url.includes('/resolution-feedback')) {
        return new Response(JSON.stringify({}), { status: 200 })
      }
      return new Response(
        JSON.stringify({
          grievance_id: '00000000-0000-4000-8000-000000009103',
          tracking_ref: 'LS-2026-PRG0003',
          canonical_status: 'IN_PROGRESS',
          eligible_for_feedback: false,
          eligible_for_dispute: false,
          feedback: null,
          disputes: [],
          has_active_dispute: false,
          o3_integration_status: 'PENDING_O3_ENGINE',
        }),
        { status: 200 },
      )
    })

    window.localStorage.setItem('loksuno.preauth_language', 'mr')

    render(
      <LocaleProvider>
        <GrievanceDetailScreen
          detail={buildSampleGrievance('IN_PROGRESS')}
          isLoading={false}
          errorMessage={null}
          justSubmitted={false}
          showResolutionFeedback={true}
          onBack={vi.fn()}
          onRetry={vi.fn()}
        />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(
        screen.getByText(
          "तक्रार 'निवारण झाले' किंवा 'बंद' स्थितीत गेल्यानंतरच अभिप्राय आणि आक्षेप नोंदवता येतील.",
        ),
      ).toBeInTheDocument()
    })
  })

  it('stages optional citizen dispute counter-evidence and sends evidence_ids with immutable dispute submission', async () => {
    mockAuthenticatedSession()

    const capturedDisputePayload: {
      value: {
        dispute_reason?: string
        resolution_attempt_id?: string | null
        evidence_ids?: string[]
      } | null
    } = { value: null }

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      const method = (init?.method ?? 'GET').toUpperCase()

      if (url.endsWith('/resolution-feedback') && method === 'GET') {
        return new Response(
          JSON.stringify({
            grievance_id: '00000000-0000-4000-8000-000000009101',
            tracking_ref: 'LS-2026-RES0001',
            canonical_status: 'RESOLVED',
            eligible_for_feedback: false,
            eligible_for_dispute: true,
            feedback: null,
            disputes: [],
            has_active_dispute: false,
            o3_integration_status: 'PENDING_O3_ENGINE',
          }),
          { status: 200 },
        )
      }
      if (url.endsWith('/resolution-evidence') && method === 'GET') {
        return new Response(
          JSON.stringify({
            grievance_id: '00000000-0000-4000-8000-000000009101',
            tracking_ref: 'LS-2026-RES0001',
            canonical_status: 'RESOLVED',
            attempts: [
              {
                id: 'attempt-res-99',
                attempt_number: 1,
                resolution_note: 'Replaced leaking gasket.',
                review_outcome: 'APPROVED',
                review_note: 'Approved after review.',
                is_citizen_visible: true,
                created_at: '2026-11-29T10:00:00Z',
                finalized_at: '2026-11-29T11:00:00Z',
                evidence: [],
              },
            ],
            staged_dispute_evidence: [],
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
      if (url.endsWith('/disputes') && method === 'POST') {
        capturedDisputePayload.value = JSON.parse(String(init?.body))
        return new Response(
          JSON.stringify({
            id: 'disp-ev-1',
            grievance_id: '00000000-0000-4000-8000-000000009101',
            tracking_ref: 'LS-2026-RES0001',
            dispute_reason: capturedDisputePayload.value?.dispute_reason ?? '',
            supporting_explanation: null,
            grievance_status_at_dispute: 'RESOLVED',
            review_status: 'PENDING',
            related_status_history_id: null,
            review_decision_note: null,
            reviewed_at: null,
            created_at: '2026-11-30T12:00:00Z',
            o3_transition_applied: false,
            resolution_attempt_id: 'attempt-res-99',
            evidence: [
              {
                id: 'ev-disp-1',
                grievance_id: '00000000-0000-4000-8000-000000009101',
                resolution_attempt_id: 'attempt-res-99',
                dispute_id: 'disp-ev-1',
                evidence_role: 'DISPUTE_COUNTER_PROOF',
                upload_state: 'FINALIZED',
                original_filename: 'still-leaking.jpg',
                verified_mime_type: 'image/jpeg',
                file_size_bytes: 12000,
                media_kind: 'IMAGE',
                image_width: 640,
                image_height: 480,
                is_citizen_visible: true,
                created_at: '2026-11-30T11:59:00Z',
              },
            ],
          }),
          { status: 201 },
        )
      }
      return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404 })
    })

    const OriginalXhr = globalThis.XMLHttpRequest
    class MockUploadXhr {
      status = 201
      responseText = JSON.stringify({
        id: 'ev-disp-1',
        grievance_id: '00000000-0000-4000-8000-000000009101',
        resolution_attempt_id: null,
        dispute_id: null,
        evidence_role: 'DISPUTE_COUNTER_PROOF',
        upload_state: 'STAGED',
        original_filename: 'still-leaking.jpg',
        verified_mime_type: 'image/jpeg',
        file_size_bytes: 12000,
        media_kind: 'IMAGE',
        image_width: 640,
        image_height: 480,
        is_citizen_visible: false,
        created_at: '2026-11-30T11:58:00Z',
      })
      upload: { onprogress?: (ev: ProgressEvent) => void } = {}
      onload: (() => void) | null = null
      onerror: (() => void) | null = null
      open() {}
      setRequestHeader() {}
      send() {
        this.upload.onprogress?.({ lengthComputable: true, loaded: 100, total: 100 } as ProgressEvent)
        Promise.resolve().then(() => this.onload?.())
      }
    }
    vi.stubGlobal('XMLHttpRequest', MockUploadXhr)

    try {
      render(
        <LocaleProvider>
          <GrievanceDetailScreen
            detail={buildSampleGrievance('RESOLVED')}
            isLoading={false}
            errorMessage={null}
            justSubmitted={false}
            showResolutionFeedback={true}
            onBack={vi.fn()}
            onRetry={vi.fn()}
          />
        </LocaleProvider>,
      )

      await waitFor(() => {
        expect(screen.getByText('Replaced leaking gasket.')).toBeInTheDocument()
      })
      expect(
        screen.getByText(/LokSuno does not automatically certify physical completion/i),
      ).toBeInTheDocument()

      fireEvent.click(screen.getByRole('button', { name: 'Dispute this resolution' }))
      const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
      const file = new File([new Uint8Array([0xff, 0xd8, 0xff])], 'still-leaking.jpg', {
        type: 'image/jpeg',
      })
      fireEvent.change(fileInput, { target: { files: [file] } })

      await waitFor(() => {
        expect(screen.getByText(/still-leaking\.jpg/)).toBeInTheDocument()
      })

      fireEvent.change(screen.getByLabelText('Dispute reason'), {
        target: { value: 'Water still pooling at gate' },
      })
      fireEvent.click(screen.getByRole('button', { name: 'Submit Dispute Request' }))

      await waitFor(() => {
        expect(capturedDisputePayload.value).not.toBeNull()
      })
      expect(capturedDisputePayload.value?.resolution_attempt_id).toBe('attempt-res-99')
      expect(capturedDisputePayload.value?.evidence_ids).toEqual(['ev-disp-1'])
    } finally {
      vi.stubGlobal('XMLHttpRequest', OriginalXhr)
    }
  })
})
