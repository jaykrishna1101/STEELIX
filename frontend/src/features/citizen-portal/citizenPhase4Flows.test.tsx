import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests, signOutCitizenSession } from '../../services/authService'
import { getStoredAvatar, saveStoredAvatar } from '../../services/avatarStorage'
import * as deptAiApi from '../department-ai/api'
import { CitizenSupportCompanion } from './../ai-support/CitizenSupportCompanion'
import type {
  CategoryMasterItem,
  CitizenProfile,
  GrievanceDetail,
  GrievanceListResponse,
  JurisdictionItem,
} from '../../types/citizen'
import { CitizenEmailClaimPanel } from './CitizenEmailClaimPanel'
import { CitizenSettingsPage } from './CitizenSettingsPage'
import { GrievanceDetailScreen } from './GrievanceDetailScreen'
import { MyGrievancesScreen } from './MyGrievancesScreen'
import { NewGrievanceScreen } from './NewGrievanceScreen'

vi.mock('react-leaflet', () => ({
  MapContainer: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  TileLayer: () => <div />,
  Marker: () => <div />,
  Circle: () => <div />,
  CircleMarker: () => <div />,
  GeoJSON: () => <div />,
  Popup: ({ children }: { children?: React.ReactNode }) => <div>{children}</div>,
  useMap: () => ({
    getZoom: () => 16,
    getBounds: () => ({
      getNorth: () => 19.3,
      getSouth: () => 19.0,
      getEast: () => 77.5,
      getWest: () => 77.1,
    }),
    setView: vi.fn(),
    fitBounds: vi.fn(),
  }),
  useMapEvents: () => ({
    getZoom: () => 16,
    getBounds: () => ({
      getNorth: () => 19.3,
      getSouth: () => 19.0,
      getEast: () => 77.5,
      getWest: () => 77.1,
    }),
  }),
}))

const SAMPLE_CATEGORIES: CategoryMasterItem[] = [
  {
    category_id: 'C003',
    category_name: 'Water Supply',
    subcategory: 'Pipeline leakage',
    responsible_department_id: 'dept-2',
    responsible_department_code: 'D002',
    responsible_department_name: 'Water Supply Department',
    sla_days: 3,
    default_priority: 'HIGH',
    sensitive: false,
    identity_hiding: false,
  },
]

const SAMPLE_JURISDICTIONS: JurisdictionItem[] = [
  {
    id: 'jur-nanded',
    jurisdiction_code: 'TALUKA-NANDED',
    name: 'Nanded',
    jurisdiction_level: 'TALUKA',
  },
]

const SAMPLE_PROFILE: CitizenProfile = {
  id: 'citizen-phase4-1',
  email: 'asha.patil@example.com',
  display_name: 'Asha Patil',
  preferred_language: 'en',
  profile_complete: true,
  account_role: 'citizen',
}

function makeSessionAuthMock(userId = 'citizen-phase4-1', email = 'asha.patil@example.com') {
  return {
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-jwt',
          user: { id: userId, email },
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
  }
}

describe('Phase 4 Citizen & Sahayak Redesign Regressions', () => {
  beforeEach(() => {
    window.localStorage.clear()
    window.sessionStorage.clear()
    window.history.replaceState({}, '', '/portal')
    setAuthClientForTests(makeSessionAuthMock())
  })

  afterEach(() => {
    cleanup()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
  })

  it('F-11: reuses exact Idempotency-Key when POST /grievances times out and user retries', async () => {
    const idempotencyKeys: string[] = []
    let attempts = 0

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.endsWith('/api/v1/grievances') && init?.method === 'POST') {
        attempts += 1
        const headers = new Headers(init.headers)
        idempotencyKeys.push(headers.get('Idempotency-Key') ?? '')
        if (attempts === 1) {
          throw new TypeError('Network timeout')
        }
        return new Response(
          JSON.stringify({
            id: 'grv-idem-1',
            tracking_ref: 'LS-2026-IDEM001',
            title: 'Repeated leak check without duplicates',
            description: 'Main pipeline bursting outside primary school gate.',
            category_id: 'C003',
            category_name: 'Water Supply',
            subcategory: 'Pipeline leakage',
            department_name: 'Water Supply Department',
            taluka_name: 'Nanded',
            locality: 'Shivaji Nagar',
            canonical_status: 'SUBMITTED',
            status_label: 'Submitted',
            priority: 'HIGH',
            is_sensitive: false,
            identity_hiding: false,
            sla_days: 3,
            sla_due_at: '2026-12-14T10:00:00Z',
            created_at: '2026-12-11T10:00:00Z',
            updated_at: '2026-12-11T10:00:00Z',
            status_history: [],
          }),
          { status: 201 },
        )
      }
      return new Response('{}', { status: 200 })
    })

    const onCreated = vi.fn()
    render(
      <LocaleProvider>
        <NewGrievanceScreen
          citizenUserId={SAMPLE_PROFILE.id}
          profile={SAMPLE_PROFILE}
          categories={SAMPLE_CATEGORIES}
          jurisdictions={SAMPLE_JURISDICTIONS}
          catalogLoading={false}
          catalogError={null}
          onRetryCatalog={vi.fn()}
          onCreated={onCreated}
          onCancel={vi.fn()}
        />
      </LocaleProvider>,
    )

    fireEvent.change(screen.getByLabelText(/Complaint title/i), {
      target: { value: 'Repeated leak check without duplicates' },
    })
    fireEvent.change(screen.getByLabelText(/^Category/i), { target: { value: 'Water Supply' } })
    fireEvent.change(screen.getByLabelText(/Subcategory/i), { target: { value: 'C003' } })
    fireEvent.change(screen.getByLabelText(/Complaint description/i), {
      target: { value: 'Main pipeline bursting outside primary school gate.' },
    })
    fireEvent.click(screen.getByRole('button', { name: /→ Continue/ }))

    fireEvent.change(screen.getByLabelText(/Taluka/i), { target: { value: 'jur-nanded' } })
    fireEvent.change(screen.getByLabelText(/Locality \/ Area/i), { target: { value: 'Shivaji Nagar' } })
    fireEvent.click(screen.getByRole('button', { name: /→ Continue/ }))
    fireEvent.click(screen.getByRole('button', { name: /→ Continue/ }))

    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(screen.getByRole('button', { name: /Submit Grievance/i }))

    await waitFor(() => {
      expect(screen.getByRole('alert')).toBeInTheDocument()
    })
    expect(onCreated).not.toHaveBeenCalled()

    // Retrying submits with the exact same Idempotency-Key so backend never creates a duplicate
    fireEvent.click(screen.getByRole('button', { name: /Submit Grievance/i }))
    await waitFor(() => {
      expect(onCreated).toHaveBeenCalledTimes(1)
    })
    expect(idempotencyKeys).toHaveLength(2)
    expect(idempotencyKeys[0]).not.toBe('')
    expect(idempotencyKeys[0]).toBe(idempotencyKeys[1])
  })

  it('F-15 / F-18: surfaces honest Sahayak provider error and keeps manual reporting link active', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('AI backend unreachable'))
    const onManual = vi.fn()

    render(
      <LocaleProvider>
        <CitizenSupportCompanion
          variant="inline"
          userId="citizen-phase4-1"
          onOpenManualForm={onManual}
        />
      </LocaleProvider>,
    )

    fireEvent.change(screen.getByPlaceholderText(/Describe your issue/i), {
      target: { value: 'Water tank empty since morning' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    await waitFor(() => {
      expect(screen.getByText(/Unable to reach the support service right now/i)).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: /Fill a grievance form instead/i }))
    expect(onManual).toHaveBeenCalledTimes(1)
  })

  it('F-23 / F-24 / P-09: supports search, sort, pagination, List/Map toggle, private notranslate guards, and Ask Sahayak event', async () => {
    const manyItems: GrievanceListResponse = {
      counts: { total: 12, under_review: 12, in_progress: 0, resolved: 0, closed: 0 },
      items: Array.from({ length: 12 }, (_, idx) => ({
        id: `grv-${idx + 1}`,
        tracking_ref: `LS-2026-PG${String(idx + 1).padStart(3, '0')}`,
        title: `Civic Issue #${idx + 1} near Ward ${idx + 1}`,
        category_id: 'C003',
        category_name: 'Water Supply',
        subcategory: 'Pipeline leakage',
        department_name: 'Water Supply Department',
        taluka_name: 'Nanded',
        locality: idx === 10 ? 'Station Road Vazirabad' : `Sector ${idx + 1}`,
        canonical_status: idx === 0 ? 'RESOLVED' : 'SUBMITTED',
        status_label: idx === 0 ? 'Resolved' : 'Submitted',
        status_group: idx === 0 ? 'resolved' : 'under_review',
        is_sensitive: false,
        sla_days: 3,
        sla_due_at: '2026-12-15T10:00:00Z',
        created_at: `2026-12-${String(11 - Math.floor(idx / 2)).padStart(2, '0')}T10:00:00Z`,
        updated_at: `2026-12-${String(11 - Math.floor(idx / 2)).padStart(2, '0')}T10:00:00Z`,
      })),
    }

    const onViewMode = vi.fn()
    const onOpenDetail = vi.fn()

    render(
      <LocaleProvider>
        <MyGrievancesScreen
          data={manyItems}
          categories={SAMPLE_CATEGORIES}
          activeFilter="all"
          viewMode="list"
          isLoading={false}
          errorMessage={null}
          onChangeFilter={vi.fn()}
          onChangeViewMode={onViewMode}
          onRetry={vi.fn()}
          onOpenDetail={onOpenDetail}
          onRaiseNew={vi.fn()}
        />
      </LocaleProvider>,
    )

    expect(screen.getByText('Showing 1–10 of 12')).toBeInTheDocument()
    expect(screen.getByText(/Action needed: review resolution/i)).toBeInTheDocument()

    // Search filters down cleanly to Page 1 item #11
    fireEvent.change(screen.getByPlaceholderText(/Search tracking ID, title, or locality/i), {
      target: { value: 'Vazirabad' },
    })
    expect(screen.getByText('LS-2026-PG011')).toBeInTheDocument()

    // Map segmented switch delegates cleanly
    fireEvent.click(screen.getByRole('button', { name: 'Search nearby on map' }))
    expect(onViewMode).toHaveBeenCalledWith('map')

    cleanup()

    const detail: GrievanceDetail = {
      id: 'grv-priv-1',
      tracking_ref: 'LS-2026-PRIV1',
      title: 'Private pipeline complaint',
      description: 'Sensitive complainant locality description.',
      desired_outcome: 'Inspect street supply pressure immediately.',
      category_id: 'C003',
      category_name: 'Water Supply',
      subcategory: 'Pipeline leakage',
      department_name: 'Water Supply Department',
      taluka_name: 'Nanded',
      locality: 'Vazirabad Main Chowk',
      canonical_status: 'SUBMITTED',
      status_label: 'Submitted',
      priority: 'HIGH',
      is_sensitive: false,
      identity_hiding: false,
      sla_days: 3,
      sla_due_at: '2026-12-14T10:00:00Z',
      created_at: '2026-12-11T10:00:00Z',
      updated_at: '2026-12-11T10:00:00Z',
      status_history: [],
    }

    const onAskSahayak = vi.fn()
    render(
      <LocaleProvider>
        <GrievanceDetailScreen
          detail={detail}
          isLoading={false}
          errorMessage={null}
          justSubmitted={true}
          onBack={vi.fn()}
          onBackHome={vi.fn()}
          onAskSahayak={onAskSahayak}
          onRetry={vi.fn()}
        />
      </LocaleProvider>,
    )

    // P-09: private content carries translate="no" + notranslate classes
    const privateParagraph = screen.getByText('Sensitive complainant locality description.')
    expect(privateParagraph).toHaveAttribute('translate', 'no')
    expect(privateParagraph).toHaveAttribute('data-private-content', 'true')
    expect(privateParagraph.className).toContain('notranslate')

    fireEvent.click(screen.getByRole('button', { name: /Ask Sahayak about this grievance/i }))
    expect(onAskSahayak).toHaveBeenCalledWith('LS-2026-PRIV1')
  })

  it('F-51 & Settings: claims emailed complaint via token, preserves errors, and partitions avatars on sign-out', async () => {
    await saveStoredAvatar('data:image/png;base64,CITIZENA', 'citizen-phase4-1')
    expect(getStoredAvatar('citizen-phase4-1')).toBe('data:image/png;base64,CITIZENA')

    window.history.replaceState({}, '', '/portal/settings?section=claim&token=CLAIM-TOKEN-999')
    const claimSpy = vi
      .spyOn(deptAiApi, 'claimCitizenEmailIntake')
      .mockRejectedValueOnce(new Error('Email mismatch: sender does not match signed-in account'))
      .mockResolvedValueOnce({
        intake_item_id: 'intake-1',
        grievance_id: 'grv-email-1',
        tracking_ref: 'LS-2026-MAIL99',
        identity_status: 'VERIFIED_OWNER',
        processing_status: 'CONVERTED_TO_GRIEVANCE',
        triage_run_id: null,
        work_item_id: null,
      })

    const onClaimed = vi.fn()
    render(
      <LocaleProvider>
        <CitizenEmailClaimPanel onClaimed={onClaimed} />
      </LocaleProvider>,
    )

    expect(screen.getByDisplayValue('CLAIM-TOKEN-999')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Claim grievance' }))

    await waitFor(() => {
      expect(screen.getByRole('alert').textContent).toContain('sender does not match')
    })

    // Retrying succeeds and links cleanly to tracking ref
    fireEvent.click(screen.getByRole('button', { name: 'Claim grievance' }))
    await waitFor(() => {
      expect(screen.getByText('LS-2026-MAIL99')).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: 'Open grievance' }))
    expect(onClaimed).toHaveBeenCalledWith('LS-2026-MAIL99')
    expect(claimSpy).toHaveBeenCalledTimes(2)

    cleanup()

    // CitizenSettingsPage exposes section controls cleanly
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ purposes: [], records: [] }), { status: 200 }),
    )
    render(<CitizenSettingsPage />)
    expect(screen.getByRole('button', { name: 'Claim Emailed Grievance' })).toBeInTheDocument()

    // Signing out wipes local avatar storage so next user cannot inherit previous avatar
    await signOutCitizenSession()
    expect(getStoredAvatar('citizen-phase4-1')).toBeNull()
  })

  it('preserves canonical /portal/report route when Supabase emits INITIAL_SESSION auth event', async () => {
    window.history.replaceState({}, '', '/portal/report')
    let onAuthCb: ((event: string, session: unknown) => void) | undefined
    setAuthClientForTests({
      signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
      getSession: vi.fn().mockResolvedValue({
        data: {
          session: {
            access_token: 'mock-jwt',
            user: { id: 'citizen-phase4-1', email: 'asha.patil@example.com' },
          },
        },
        error: null,
      }),
      signOut: vi.fn().mockResolvedValue({ error: null }),
      onAuthStateChange: vi.fn().mockImplementation((cb) => {
        onAuthCb = cb
        return { data: { subscription: { unsubscribe: vi.fn() } } }
      }),
      exchangeCodeForSession: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
      verifyOtp: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
    })

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.endsWith('/api/v1/admin/me') || url.includes('/api/v1/officer/')) {
        return new Response(JSON.stringify({ detail: 'Forbidden' }), { status: 403 })
      }
      if (url.endsWith('/api/v1/me/profile')) {
        return new Response(JSON.stringify(SAMPLE_PROFILE), { status: 200 })
      }
      if (url.endsWith('/api/v1/catalog/categories')) {
        return new Response(JSON.stringify(SAMPLE_CATEGORIES), { status: 200 })
      }
      if (url.endsWith('/api/v1/catalog/jurisdictions')) {
        return new Response(JSON.stringify(SAMPLE_JURISDICTIONS), { status: 200 })
      }
      return new Response(JSON.stringify({ counts: {}, items: [] }), { status: 200 })
    })

    const { CitizenPortal } = await import('./CitizenPortal')
    render(<CitizenPortal />)

    // Simulate Supabase emitting INITIAL_SESSION right after mount
    onAuthCb?.('INITIAL_SESSION', {
      access_token: 'mock-jwt',
      user: { id: 'citizen-phase4-1', email: 'asha.patil@example.com' },
    })

    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: '1. Describe the issue and category' }),
      ).toBeInTheDocument()
    })
  })
})
