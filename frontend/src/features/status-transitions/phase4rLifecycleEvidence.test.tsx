import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import { StatusTransitionPanel } from './StatusTransitionPanel'

function mockOfficerAuth() {
  setAuthClientForTests({
    signInWithOtp: vi.fn(),
    getSession: vi.fn().mockResolvedValue({
      data: { session: { access_token: 'tok-off', user: { id: 'off-1', email: 'o@gov.in' } } },
      error: null,
    }),
    signOut: vi.fn(),
    onAuthStateChange: vi.fn().mockReturnValue({ data: { subscription: { unsubscribe: vi.fn() } } }),
    exchangeCodeForSession: vi.fn(),
    verifyOtp: vi.fn(),
  })
}

describe('Phase 4R Officer Resolution Lifecycle Evidence & Safety Gates', () => {
  afterEach(() => {
    cleanup()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('blocks gated video uploads, stages JPEG photos, supports retry recovery, and preserves staged files across 409 conflicts', async () => {
    mockOfficerAuth()

    let attemptVersion = 3
    let transitionAttempts = 0
    let stagedItems = [
      {
        id: 'ev-res-initial',
        grievance_id: 'g-1',
        resolution_attempt_id: 'att-99',
        dispute_id: null,
        evidence_role: 'RESOLUTION_PROOF',
        upload_state: 'STAGED',
        original_filename: 'valve-repaired.jpg',
        verified_mime_type: 'image/jpeg',
        file_size_bytes: 98000,
        media_kind: 'IMAGE',
        image_width: 1024,
        image_height: 768,
        is_citizen_visible: false,
        created_at: '2026-12-12T10:00:00Z',
      },
    ]

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      const method = (init?.method ?? 'GET').toUpperCase()

      if (url.endsWith('/allowed-transitions') && method === 'GET') {
        return new Response(
          JSON.stringify({
            grievance_id: 'g-1',
            tracking_ref: 'LS-2026-RES9',
            current_status: 'IN_PROGRESS',
            current_label: 'In Progress',
            version: attemptVersion,
            auto_resolution_allowed: true,
            allowed_transitions: [
              {
                to_status: 'RESOLUTION_PENDING_REVIEW',
                label: 'Submit Resolution for Review',
                requires_reason: false,
                supervisor_only: false,
              },
            ],
          }),
          { status: 200 },
        )
      }

      if (url.endsWith('/resolution-context') && method === 'GET') {
        return new Response(
          JSON.stringify({
            grievance_id: 'g-1',
            tracking_ref: 'LS-2026-RES9',
            canonical_status: 'IN_PROGRESS',
            active_attempt: {
              id: 'att-99',
              attempt_number: 1,
              resolution_note: '',
              review_outcome: 'PENDING',
              review_note: null,
              is_citizen_visible: false,
              created_at: '2026-12-12T09:59:00Z',
              finalized_at: null,
              evidence: stagedItems,
            },
            attempts: [],
            dispute_evidence: [],
            capabilities: {
              max_resolution_files_per_attempt: 5,
              max_image_file_size_mb: 10,
              max_dispute_files: 3,
              video: {
                enabled: false,
                gated_reason: 'Video uploads are gated until dedicated private media sanitization is provisioned.',
                max_file_size_mb: 25,
                max_duration_seconds: 60,
              },
            },
          }),
          { status: 200 },
        )
      }

      if (url.endsWith('/status') && method === 'POST') {
        transitionAttempts += 1
        if (transitionAttempts === 1) {
          attemptVersion = 4
          return new Response(JSON.stringify({ detail: 'Version conflict' }), { status: 409 })
        }
        return new Response(
          JSON.stringify({
            grievance_id: 'g-1',
            tracking_ref: 'LS-2026-RES9',
            from_status: 'IN_PROGRESS',
            to_status: 'RESOLUTION_PENDING_REVIEW',
            status_label: 'Resolution Pending Review',
            version: 5,
            status_history_id: 'h-9',
            resolved_at: null,
            closed_at: null,
            updated_at: '2026-12-12T10:15:00Z',
          }),
          { status: 200 },
        )
      }

      return new Response(JSON.stringify({ detail: 'Unexpected endpoint' }), { status: 404 })
    })

    let xhrAttempt = 0
    class FlakyThenSuccessXhr {
      status = 201
      responseText = ''
      upload: { onprogress?: (ev: ProgressEvent) => void } = {}
      onload: (() => void) | null = null
      onerror: (() => void) | null = null
      open() {}
      setRequestHeader() {}
      send() {
        xhrAttempt += 1
        if (xhrAttempt === 1) {
          this.status = 502
          this.responseText = JSON.stringify({ detail: 'Transient storage gateway failure' })
          Promise.resolve().then(() => this.onload?.())
          return
        }
        const added = {
          id: 'ev-res-retried',
          grievance_id: 'g-1',
          resolution_attempt_id: 'att-99',
          dispute_id: null,
          evidence_role: 'RESOLUTION_PROOF',
          upload_state: 'STAGED',
          original_filename: 'second-angle.png',
          verified_mime_type: 'image/png',
          file_size_bytes: 51200,
          media_kind: 'IMAGE',
          image_width: 800,
          image_height: 600,
          is_citizen_visible: false,
          created_at: '2026-12-12T10:02:00Z',
        }
        stagedItems = [...stagedItems, added]
        this.status = 201
        this.responseText = JSON.stringify(added)
        Promise.resolve().then(() => this.onload?.())
      }
    }
    vi.stubGlobal('XMLHttpRequest', FlakyThenSuccessXhr)

    render(
      <LocaleProvider isAuthenticated>
        <StatusTransitionPanel grievanceRefOrId="LS-2026-RES9" />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText(/valve-repaired\.jpg/)).toBeInTheDocument()
      expect(
        screen.getByText(
          'Video uploads are gated until dedicated private media sanitization is provisioned.',
        ),
      ).toBeInTheDocument()
    })

    // 1. Gated video file is rejected before upload
    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
    const videoFile = new File([new Uint8Array([0, 0, 0, 24])], 'clip.mp4', { type: 'video/mp4' })
    fireEvent.change(fileInput, { target: { files: [videoFile] } })
    expect(screen.getAllByRole('alert')[0].textContent).toMatch(/Video uploads are gated/i)

    // 2. Photo upload fails first, then succeeds on Retry
    const pngFile = new File([new Uint8Array([0x89, 0x50, 0x4e, 0x47])], 'second-angle.png', {
      type: 'image/png',
    })
    fireEvent.change(fileInput, { target: { files: [pngFile] } })

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Retry Upload' })).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: 'Retry Upload' }))

    await waitFor(() => {
      expect(screen.getByText(/second-angle\.png/)).toBeInTheDocument()
    })

    // 3. Review -> 409 preserves staged files and forces explicit reconfirmation
    fireEvent.change(screen.getByLabelText(/Resolution explanation/i), {
      target: { value: 'Replaced gate valve and pressure tested.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Review Resolution Submission' }))
    fireEvent.click(screen.getByRole('button', { name: 'Confirm & Submit Resolution' }))

    await waitFor(() => {
      expect(
        screen.getByText(/Case state changed concurrently \(409\)\. Latest status, version, and staged files were preserved/i),
      ).toBeInTheDocument()
    })
    // Staged evidence remains intact & review step was closed requiring fresh review
    expect(screen.getByText(/valve-repaired\.jpg/)).toBeInTheDocument()
    expect(screen.getByText(/second-angle\.png/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Confirm & Submit Resolution' })).not.toBeInTheDocument()
    expect(transitionAttempts).toBe(1)

    // Reconfirm explicitly at refreshed v4
    fireEvent.click(screen.getByRole('button', { name: 'Review Resolution Submission' }))
    expect(screen.getByText(/Review resolution submission.*v4/i)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Confirm & Submit Resolution' }))

    await waitFor(() => {
      expect(screen.getByRole('status')).toBeInTheDocument()
    })
    expect(transitionAttempts).toBe(2)
  })

  it('still allows text-only resolution submission without uploading any attachments', async () => {
    mockOfficerAuth()

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      const method = (init?.method ?? 'GET').toUpperCase()
      if (url.endsWith('/allowed-transitions')) {
        return new Response(
          JSON.stringify({
            grievance_id: 'g-2',
            tracking_ref: 'LS-2026-TXT1',
            current_status: 'IN_PROGRESS',
            current_label: 'In Progress',
            version: 1,
            auto_resolution_allowed: true,
            allowed_transitions: [
              { to_status: 'RESOLVED', label: 'Mark Resolved', requires_reason: false, supervisor_only: false },
            ],
          }),
          { status: 200 },
        )
      }
      if (url.endsWith('/resolution-context')) {
        return new Response(
          JSON.stringify({
            grievance_id: 'g-2',
            tracking_ref: 'LS-2026-TXT1',
            canonical_status: 'IN_PROGRESS',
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
      if (url.endsWith('/status') && method === 'POST') {
        return new Response(
          JSON.stringify({
            grievance_id: 'g-2',
            tracking_ref: 'LS-2026-TXT1',
            from_status: 'IN_PROGRESS',
            to_status: 'RESOLVED',
            status_label: 'Resolved',
            version: 2,
            status_history_id: 'h-txt',
            resolved_at: '2026-12-12T11:00:00Z',
            closed_at: null,
            updated_at: '2026-12-12T11:00:00Z',
          }),
          { status: 200 },
        )
      }
      return new Response(JSON.stringify({}), { status: 404 })
    })

    render(
      <LocaleProvider isAuthenticated>
        <StatusTransitionPanel grievanceRefOrId="LS-2026-TXT1" />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Review Resolution Submission' })).toBeInTheDocument()
    })
    fireEvent.change(screen.getByLabelText(/Resolution explanation/i), {
      target: { value: 'Issue resolved during billing reconciliation.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Review Resolution Submission' }))
    expect(screen.getByText(/Attached resolution photos: 0/i)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Confirm & Submit Resolution' }))

    await waitFor(() => {
      expect(screen.getByRole('status')).toBeInTheDocument()
    })
  })
})
