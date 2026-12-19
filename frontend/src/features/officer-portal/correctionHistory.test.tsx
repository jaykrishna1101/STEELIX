import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import type { CitizenCorrectionHistoryResponse, OfficerCorrectionQueueResponse } from '../../types/citizen'
import { CitizenCorrectionSection } from '../citizen-portal/CitizenCorrectionSection'
import { OfficerCorrectionQueuePage } from './OfficerCorrectionQueuePage'

function mockSignedInUser() {
  setAuthClientForTests({
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-token',
          user: { id: '00000000-0000-4000-8000-000000000201', email: 'user@loksuno.in' },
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

function buildCitizenHistory(): CitizenCorrectionHistoryResponse {
  return {
    grievance_id: '00000000-0000-4000-8000-00000000f101',
    tracking_ref: 'LS-COR-001',
    current_version: 2,
    original_submission: {
      grievance_id: '00000000-0000-4000-8000-00000000f101',
      original_title: 'Original pipe leak title',
      original_public_summary: 'Original summary text',
      original_category_id: 'C003',
      original_jurisdiction_id: null,
      original_broad_taluka: 'Nanded',
      original_broad_locality: 'Old Ward 1',
      original_submitted_at: '2026-11-01T08:00:00Z',
    },
    current_values: {
      title: 'Updated pipe leak title',
      broad_locality: 'Ward 8',
    },
    requests: [
      {
        id: 'req-1',
        grievance_id: '00000000-0000-4000-8000-00000000f101',
        tracking_ref: 'LS-COR-001',
        status: 'APPROVED',
        correction_reason: 'Updated ward number',
        changes: [
          {
            field_name: 'broad_locality',
            field_label: 'Locality',
            previous_value: 'Old Ward 1',
            requested_value: 'Ward 8',
          },
        ],
        grievance_version_at_request: 1,
        reviewer_label: 'Authorized Staff ABC123',
        reviewed_at: '2026-11-02T10:00:00Z',
        decision_reason: 'Verified ward map',
        applied_at: '2026-11-02T10:00:00Z',
        p1_audit_event_id: 'p1-evt-9001',
        created_at: '2026-11-01T09:00:00Z',
        updated_at: '2026-11-02T10:00:00Z',
      },
    ],
    p1_audit_writer_available: false,
    p1_unavailable_reason: 'Immutable P1 audit writer is pending integration.',
  }
}

describe('P9 Complaint Correction History UI', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    setAuthClientForTests(null)
  })

  it('renders original vs current values, validates form, and submits correction request', async () => {
    mockSignedInUser()
    const historyPayload = buildCitizenHistory()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (_url, init) => {
      if (init?.method === 'POST') {
        return new Response(JSON.stringify(historyPayload.requests[0]), {
          status: 201,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      return new Response(JSON.stringify(historyPayload), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    })

    const { container } = render(
      <LocaleProvider>
        <CitizenCorrectionSection trackingRef="LS-COR-001" canonicalStatus="SUBMITTED" />
      </LocaleProvider>,
    )

    expect(await screen.findByText('Original pipe leak title')).toBeTruthy()
    expect(screen.getByText('Updated pipe leak title')).toBeTruthy()
    expect(screen.getByText('Immutable P1 audit writer is pending integration.')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Request correction' }))
    fireEvent.click(screen.getByRole('button', { name: 'Submit correction request' }))
    expect(await screen.findByRole('alert')).toBeTruthy()

    fireEvent.change(screen.getByLabelText('Proposed new value'), { target: { value: 'Ward 9' } })
    fireEvent.change(screen.getByLabelText('Reason for correction'), {
      target: { value: 'Corrected ward boundary' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Submit correction request' }))

    await waitFor(() => {
      expect(
        fetchSpy.mock.calls.some(([url]) => String(url).includes('/correction-requests')),
      ).toBe(true)
    })

    const axeResults = await axe.run(container)
    expect(axeResults.violations).toEqual([])
  })

  it('renders officer correction queue with P1 unavailable approve guard and reject flow', async () => {
    mockSignedInUser()
    const queuePayload: OfficerCorrectionQueueResponse = {
      requests: [
        {
          id: 'req-pending-1',
          grievance_id: '00000000-0000-4000-8000-00000000f101',
          tracking_ref: 'LS-COR-001',
          status: 'PENDING',
          correction_reason: 'Typed wrong locality',
          changes: [
            {
              field_name: 'broad_locality',
              field_label: 'Locality',
              previous_value: 'Old Ward 1',
              requested_value: 'Ward 5',
            },
          ],
          grievance_version_at_request: 1,
          reviewer_label: null,
          reviewed_at: null,
          decision_reason: null,
          applied_at: null,
          p1_audit_event_id: null,
          created_at: '2026-11-01T09:00:00Z',
          updated_at: '2026-11-01T09:00:00Z',
        },
      ],
      total: 1,
      p1_audit_writer_available: false,
      p1_unavailable_reason: 'P1 writer unavailable.',
    }

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (_url, init) => {
      if (init?.method === 'POST') {
        return new Response(
          JSON.stringify({ ...queuePayload.requests[0], status: 'REJECTED' }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        )
      }
      return new Response(JSON.stringify(queuePayload), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    })

    const { container } = render(<OfficerCorrectionQueuePage />)

    expect(await screen.findByText('Citizen Correction Requests')).toBeTruthy()
    expect(await screen.findByText('LS-COR-001')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Approve & apply' })).toHaveProperty('disabled', true)

    fireEvent.change(screen.getByLabelText('Decision reason'), {
      target: { value: 'Insufficient evidence for locality change' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Reject' }))

    await waitFor(() => {
      expect(fetchSpy.mock.calls.some(([url]) => String(url).includes('/reject'))).toBe(true)
    })

    const axeResults = await axe.run(container)
    expect(axeResults.violations).toEqual([])
  })
})
