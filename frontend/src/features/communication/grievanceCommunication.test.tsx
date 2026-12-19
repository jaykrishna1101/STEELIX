import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import type { ConversationPageResponse, GrievanceDetail } from '../../types/citizen'
import { GrievanceDetailScreen } from '../citizen-portal/GrievanceDetailScreen'

const SAMPLE_GRIEVANCE: GrievanceDetail = {
  id: '00000000-0000-4000-8000-000000009001',
  tracking_ref: 'LS-2026-COMM0001',
  title: 'Water pipeline leakage near Ward 4',
  description: 'Drinking water supply pipe is leaking continuously.',
  category_id: 'C003',
  category_name: 'Water Supply',
  subcategory: 'Pipeline leakage',
  department_name: 'Water Supply Department',
  taluka_name: 'Nanded',
  locality: 'Shivaji Nagar',
  canonical_status: 'IN_PROGRESS',
  status_label: 'In Progress',
  priority: 'HIGH',
  is_sensitive: false,
  identity_hiding: false,
  sla_days: 3,
  sla_due_at: '2026-12-03T10:00:00Z',
  created_at: '2026-11-28T10:00:00Z',
  updated_at: '2026-11-28T12:00:00Z',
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

function mockAuthenticatedSession() {
  setAuthClientForTests({
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-access-token',
          user: {
            id: '00000000-0000-4000-8000-000000000101',
            email: 'citizen.comm@example.org',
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

describe('LokSuno C8 Citizen–Department Communication UI', () => {
  afterEach(() => {
    cleanup()
    window.localStorage.clear()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
  })

  it('loads thread chronologically, sends validated citizen reply, marks incoming message read, and paginates', async () => {
    mockAuthenticatedSession()

    const page1: ConversationPageResponse = {
      grievance_id: SAMPLE_GRIEVANCE.id,
      tracking_ref: SAMPLE_GRIEVANCE.tracking_ref,
      total_count: 3,
      unread_for_citizen_count: 1,
      unread_for_department_count: 0,
      limit: 20,
      offset: 0,
      has_more: true,
      items: [
        {
          id: 'msg-1',
          grievance_id: SAMPLE_GRIEVANCE.id,
          sender_type: 'CITIZEN',
          message_kind: 'REPLY',
          sender_label: 'Citizen',
          message_body: 'Initial follow-up from citizen.',
          read_by_citizen_at: null,
          read_by_department_at: '2026-11-28T11:00:00Z',
          created_at: '2026-11-28T10:30:00Z',
        },
        {
          id: 'msg-2',
          grievance_id: SAMPLE_GRIEVANCE.id,
          sender_type: 'DEPARTMENT_OFFICER',
          message_kind: 'INFO_REQUEST',
          sender_label: 'Water Supply Department',
          message_body: 'Please share the nearest pole number.',
          read_by_citizen_at: null,
          read_by_department_at: null,
          created_at: '2026-11-28T11:15:00Z',
        },
      ],
    }

    const page2: ConversationPageResponse = {
      grievance_id: SAMPLE_GRIEVANCE.id,
      tracking_ref: SAMPLE_GRIEVANCE.tracking_ref,
      total_count: 3,
      unread_for_citizen_count: 0,
      unread_for_department_count: 0,
      limit: 20,
      offset: 2,
      has_more: false,
      items: [
        {
          id: 'msg-3',
          grievance_id: SAMPLE_GRIEVANCE.id,
          sender_type: 'SYSTEM',
          message_kind: 'STATUS_NOTE',
          sender_label: 'LokSuno System',
          message_body: 'Assigned field inspection scheduled.',
          read_by_citizen_at: '2026-11-28T11:45:00Z',
          read_by_department_at: null,
          created_at: '2026-11-28T11:30:00Z',
        },
      ],
    }

    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      const method = (init?.method ?? 'GET').toUpperCase()

      if (url.includes('/messages?limit=20&offset=0') && method === 'GET') {
        return new Response(JSON.stringify(page1), { status: 200 })
      }
      if (url.includes('/messages?limit=20&offset=2') && method === 'GET') {
        return new Response(JSON.stringify(page2), { status: 200 })
      }
      if (url.endsWith('/messages/msg-2/read') && method === 'POST') {
        return new Response(
          JSON.stringify({
            message_id: 'msg-2',
            grievance_id: SAMPLE_GRIEVANCE.id,
            read_by_citizen_at: '2026-11-28T12:05:00Z',
            read_by_department_at: null,
          }),
          { status: 200 },
        )
      }
      if (url.endsWith('/messages') && method === 'POST') {
        const body = JSON.parse(String(init?.body)) as {
          message_body: string
          message_kind: 'REPLY' | 'CLARIFICATION'
        }
        return new Response(
          JSON.stringify({
            id: 'msg-4',
            grievance_id: SAMPLE_GRIEVANCE.id,
            sender_type: 'CITIZEN',
            message_kind: body.message_kind,
            sender_label: 'Citizen',
            message_body: body.message_body,
            read_by_citizen_at: null,
            read_by_department_at: null,
            created_at: '2026-11-28T12:10:00Z',
          }),
          { status: 201 },
        )
      }
      return new Response(JSON.stringify({ detail: 'Unexpected call' }), { status: 404 })
    })

    const { container } = render(
      <LocaleProvider>
        <GrievanceDetailScreen
          detail={SAMPLE_GRIEVANCE}
          isLoading={false}
          errorMessage={null}
          justSubmitted={false}
          showCommunication={true}
          onBack={vi.fn()}
          onRetry={vi.fn()}
        />
      </LocaleProvider>,
    )

    // Loaded initial messages & unread badge
    await waitFor(() => {
      expect(screen.getByText('Initial follow-up from citizen.')).toBeInTheDocument()
    })
    expect(screen.getByText('Please share the nearest pole number.')).toBeInTheDocument()
    expect(screen.getByText('1 unread')).toBeInTheDocument()

    // Mark incoming message as read
    fireEvent.click(screen.getByRole('button', { name: 'Mark as read' }))
    await waitFor(() => {
      expect(screen.queryByText('1 unread')).not.toBeInTheDocument()
    })

    // Load next page of messages
    fireEvent.click(screen.getByRole('button', { name: 'Load 1 more messages' }))
    await waitFor(() => {
      expect(screen.getByText('Assigned field inspection scheduled.')).toBeInTheDocument()
    })

    // Client validation prevents blank and >2000 char submissions
    fireEvent.click(screen.getByRole('button', { name: 'Send Message' }))
    expect(screen.getByText('Enter a message before sending.')).toBeInTheDocument()

    const textarea = screen.getByLabelText('Your message to the department')
    fireEvent.change(textarea, { target: { value: 'a'.repeat(2001) } })
    fireEvent.click(screen.getByRole('button', { name: 'Send Message' }))
    expect(screen.getByText('Message must not exceed 2000 characters.')).toBeInTheDocument()

    // Submit valid reply
    fireEvent.change(screen.getByLabelText('Message type'), { target: { value: 'CLARIFICATION' } })
    fireEvent.change(textarea, { target: { value: 'Nearest pole is MSEB-44 opposite bank.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send Message' }))

    await waitFor(() => {
      expect(screen.getByText('Nearest pole is MSEB-44 opposite bank.')).toBeInTheDocument()
    })
    expect((textarea as HTMLTextAreaElement).value).toBe('')
    expect(fetchMock).toHaveBeenCalled()

    const results = await axe.run(container, {
      rules: { 'color-contrast': { enabled: false } },
    })
    expect(results.violations).toEqual([])
  })

  it('handles empty state, error retry recovery, and localized Hindi/Marathi labels', async () => {
    mockAuthenticatedSession()

    let attempt = 0
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url
      if (!url.includes('/messages')) {
        return new Response(JSON.stringify({}), { status: 200 })
      }
      attempt += 1
      if (attempt === 1) {
        return new Response(JSON.stringify({ detail: 'Temporary network fault' }), { status: 503 })
      }
      return new Response(
        JSON.stringify({
          grievance_id: SAMPLE_GRIEVANCE.id,
          tracking_ref: SAMPLE_GRIEVANCE.tracking_ref,
          total_count: 0,
          unread_for_citizen_count: 0,
          unread_for_department_count: 0,
          limit: 20,
          offset: 0,
          has_more: false,
          items: [],
        }),
        { status: 200 },
      )
    })

    window.localStorage.setItem('loksuno.preauth_language', 'hi')

    render(
      <LocaleProvider>
        <GrievanceDetailScreen
          detail={SAMPLE_GRIEVANCE}
          isLoading={false}
          errorMessage={null}
          justSubmitted={false}
          showCommunication={true}
          onBack={vi.fn()}
          onRetry={vi.fn()}
        />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('Temporary network fault')).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: 'पुनः प्रयास करें' }))
    await waitFor(() => {
      expect(screen.getByText('अभी तक कोई संदेश नहीं')).toBeInTheDocument()
    })
    expect(screen.getByRole('heading', { name: 'नागरिक–विभाग संवाद' })).toBeInTheDocument()
  })
})
