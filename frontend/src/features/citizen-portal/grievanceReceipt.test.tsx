import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import type { CitizenProfile, GrievanceDetail, GrievanceListResponse } from '../../types/citizen'
import { DashboardScreen } from './DashboardScreen'
import { GrievanceDetailScreen } from './GrievanceDetailScreen'
import { MyGrievancesScreen } from './MyGrievancesScreen'

const SAMPLE_PROFILE: CitizenProfile = {
  id: '00000000-0000-4000-8000-000000000201',
  email: 'citizen.receipt@example.org',
  display_name: 'Aarav Deshmukh',
  preferred_language: 'en',
  profile_complete: true,
  account_role: 'citizen',
}

const SAMPLE_LIST: GrievanceListResponse = {
  counts: {
    total: 1,
    under_review: 1,
    in_progress: 0,
    resolved: 0,
    closed: 0,
  },
  items: [
    {
      id: '00000000-0000-4000-8000-000000000501',
      tracking_ref: 'LS-2026-REC00998',
      title: 'पाणी पुरवठा खंडित / Main Pipeline Leakage',
      category_id: 'CAT-WATER-01',
      category_name: 'Water Supply',
      subcategory: 'Pipeline Leakage',
      department_name: 'Water Resources Department',
      taluka_name: 'Pune City',
      locality: 'Kothrud',
      canonical_status: 'SUBMITTED',
      status_label: 'Submitted',
      status_group: 'under_review',
      is_sensitive: false,
      sla_days: 2,
      sla_due_at: '2026-11-30T12:34:56Z',
      created_at: '2026-11-28T12:34:56Z',
      updated_at: '2026-11-28T12:34:56Z',
    },
  ],
}

const SAMPLE_DETAIL: GrievanceDetail = {
  id: '00000000-0000-4000-8000-000000000501',
  tracking_ref: 'LS-2026-REC00998',
  title: 'पाणी पुरवठा खंडित / Main Pipeline Leakage',
  description: 'Ward 12 main supply pipeline has leaked for three days.',
  category_id: 'CAT-WATER-01',
  category_name: 'Water Supply',
  subcategory: 'Pipeline Leakage',
  department_name: 'Water Resources Department',
  taluka_name: 'Pune City',
  locality: 'Kothrud',
  canonical_status: 'SUBMITTED',
  status_label: 'Submitted',
  priority: 'HIGH',
  is_sensitive: false,
  identity_hiding: false,
  sla_days: 2,
  sla_due_at: '2026-11-30T12:34:56Z',
  created_at: '2026-11-28T12:34:56Z',
  updated_at: '2026-11-28T12:34:56Z',
  status_history: [
    {
      id: '00000000-0000-4000-8000-000000000601',
      from_status: null,
      to_status: 'SUBMITTED',
      to_status_label: 'Submitted',
      actor_kind: 'CITIZEN',
      reason_code: 'INITIAL_SUBMISSION',
      safe_note: 'Grievance submitted via LokSuno citizen portal.',
      created_at: '2026-11-28T12:34:56Z',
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
            id: '00000000-0000-4000-8000-000000000201',
            email: 'citizen.receipt@example.org',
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

describe('LokSuno Grievance PDF Receipt UI Integration', () => {
  afterEach(() => {
    cleanup()
    window.localStorage.clear()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
  })

  it('downloads localized PDF receipt from immediate post-submission banner with loading state', async () => {
    mockAuthenticatedSession()

    let resolveFetch: ((res: Response) => void) | undefined
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url
      if (!url.includes('/receipt.pdf')) {
        return Promise.resolve(new Response(JSON.stringify({}), { status: 200 }))
      }
      return new Promise<Response>((resolve) => {
        resolveFetch = resolve
      })
    })

    const createUrlSpy = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:loksuno-receipt-1')
    const revokeUrlSpy = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    const anchorClicks: Array<{ download: string; href: string }> = []
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      anchorClicks.push({ download: this.download, href: this.getAttribute('href') ?? '' })
    })

    render(
      <LocaleProvider>
        <GrievanceDetailScreen
          detail={SAMPLE_DETAIL}
          isLoading={false}
          errorMessage={null}
          justSubmitted={true}
          onBack={vi.fn()}
          onRetry={vi.fn()}
        />
      </LocaleProvider>,
    )

    const button = screen.getByRole('button', { name: 'Download PDF Receipt' })
    fireEvent.click(button)

    await waitFor(() => {
      const busyButton = screen.getByRole('button', { name: 'Preparing receipt...' })
      expect(busyButton.getAttribute('aria-busy')).toBe('true')
    })

    const receiptCalls = fetchSpy.mock.calls.filter(([u]) => String(u).includes('/receipt.pdf'))
    expect(receiptCalls).toHaveLength(1)
    const [requestUrl, requestInit] = receiptCalls[0]
    expect(String(requestUrl)).toContain('/api/v1/grievances/LS-2026-REC00998/receipt.pdf')
    const headers = new Headers(requestInit?.headers)
    expect(headers.get('Authorization')).toBe('Bearer mock-access-token')
    expect(headers.get('Accept')).toBe('application/pdf')

    resolveFetch?.(
      new Response(new Blob(['%PDF-1.4\n'], { type: 'application/pdf' }), {
        status: 200,
        headers: {
          'Content-Type': 'application/pdf',
          'Content-Disposition': 'attachment; filename="LokSuno-Receipt-LS-2026-REC00998.pdf"',
        },
      }),
    )

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Download PDF Receipt' })).toBeTruthy()
    })

    expect(createUrlSpy).toHaveBeenCalledTimes(1)
    expect(anchorClicks).toEqual([
      {
        download: 'LokSuno-Receipt-LS-2026-REC00998.pdf',
        href: 'blob:loksuno-receipt-1',
      },
    ])
    expect(revokeUrlSpy).toHaveBeenCalledWith('blob:loksuno-receipt-1')
  })

  it('shows Download PDF Receipt button on existing grievance detail view and handles errors', async () => {
    mockAuthenticatedSession()
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url
      if (!url.includes('/receipt.pdf')) {
        return Promise.resolve(new Response(JSON.stringify({}), { status: 200 }))
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({ detail: 'Unable to generate grievance submission receipt right now.' }),
          {
            status: 500,
            headers: { 'Content-Type': 'application/json' },
          },
        ),
      )
    })

    render(
      <LocaleProvider>
        <GrievanceDetailScreen
          detail={SAMPLE_DETAIL}
          isLoading={false}
          errorMessage={null}
          justSubmitted={false}
          onBack={vi.fn()}
          onRetry={vi.fn()}
        />
      </LocaleProvider>,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Download PDF Receipt' }))

    await waitFor(() => {
      const alert = screen.getByRole('alert')
      expect(alert.textContent).toContain('Unable to generate grievance submission receipt right now.')
    })
  })

  it.each([
    ['hi', 'PDF रसीद डाउनलोड करें'],
    ['mr', 'PDF पावती डाउनलोड करा'],
  ])('renders translated receipt button label for %s locale', (lang, expectedLabel) => {
    window.localStorage.setItem('loksuno.preauth_language', lang)
    render(
      <LocaleProvider>
        <GrievanceDetailScreen
          detail={SAMPLE_DETAIL}
          isLoading={false}
          errorMessage={null}
          justSubmitted={false}
          onBack={vi.fn()}
          onRetry={vi.fn()}
        />
      </LocaleProvider>,
    )
    expect(screen.getByRole('button', { name: expectedLabel })).toBeTruthy()
  })

  it('renders Download PDF Receipt beside View details on Dashboard and downloads receipt', async () => {
    mockAuthenticatedSession()
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(new Blob(['%PDF-1.4\n'], { type: 'application/pdf' }), {
        status: 200,
        headers: {
          'Content-Type': 'application/pdf',
          'Content-Disposition': 'attachment; filename="LokSuno-Receipt-LS-2026-REC00998.pdf"',
        },
      }),
    )
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:loksuno-dash-1')
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    const anchorClicks: string[] = []
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      anchorClicks.push(this.download)
    })

    render(
      <LocaleProvider>
        <DashboardScreen
          profile={SAMPLE_PROFILE}
          grievanceData={SAMPLE_LIST}
          isLoading={false}
          errorMessage={null}
          onRetry={vi.fn()}
          onRaiseGrievance={vi.fn()}
          onViewAll={vi.fn()}
          onOpenDetail={vi.fn()}
        />
      </LocaleProvider>,
    )

    expect(screen.getByRole('button', { name: 'View details' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Download PDF Receipt' }))

    await waitFor(() => {
      expect(anchorClicks).toEqual(['LokSuno-Receipt-LS-2026-REC00998.pdf'])
    })
  })

  it('renders Download PDF Receipt beside Open details on My Grievances and shows error alert on failure', async () => {
    mockAuthenticatedSession()
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Receipt service temporarily unavailable.' }), {
        status: 500,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    render(
      <LocaleProvider>
        <MyGrievancesScreen
          data={SAMPLE_LIST}
          activeFilter="all"
          isLoading={false}
          errorMessage={null}
          onChangeFilter={vi.fn()}
          onRetry={vi.fn()}
          onOpenDetail={vi.fn()}
          onRaiseNew={vi.fn()}
        />
      </LocaleProvider>,
    )

    expect(screen.getByRole('button', { name: 'Open details' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Download PDF Receipt' }))

    await waitFor(() => {
      expect(screen.getByRole('alert').textContent).toContain(
        'Receipt service temporarily unavailable.',
      )
    })
  })
})
