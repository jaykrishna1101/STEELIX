import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import type { CategoryMasterItem, CitizenProfile, JurisdictionItem } from '../../types/citizen'
import { publishAgentPrefillDraft, clearAgentPrefillDraft } from '../ai-support/grievanceDraftBridge'
import { validateDraftRecord } from '../offline-drafts/offlineDraftTypes'
import { NewGrievanceScreen } from './NewGrievanceScreen'
import { ProfileScreen } from './ProfileScreen'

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
  {
    id: 'jur-mudkhed',
    jurisdiction_code: 'TALUKA-MUDKHED',
    name: 'Mudkhed',
    jurisdiction_level: 'TALUKA',
  },
]

const BASE_PROFILE: CitizenProfile = {
  id: 'citizen-1',
  email: 'asha.patil@example.com',
  display_name: 'आशा पाटील',
  preferred_language: 'en',
  profile_complete: true,
  account_role: 'citizen',
  contact_phone: '+919876543210',
  home_jurisdiction_id: 'jur-nanded',
  home_taluka_name: 'Nanded',
  home_locality: 'वजिराबाद, नांदेड',
  home_postal_code: '431601',
  home_district_name: 'Nanded',
  home_state_name: 'Maharashtra',
}

function mockAuthenticatedToken() {
  setAuthClientForTests({
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-jwt',
          user: { id: 'citizen-1', email: 'asha.patil@example.com' },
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

describe('Citizen Profile & Structured Grievance Flow', () => {
  beforeEach(() => {
    window.sessionStorage.clear()
    window.localStorage.clear()
    clearAgentPrefillDraft()
    mockAuthenticatedToken()
  })

  afterEach(() => {
    cleanup()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
  })

  it('ProfileScreen saves normalized contact & home location, derives Nanded/Maharashtra, and supports clearing', async () => {
    const sentBodies: Array<Record<string, unknown>> = []
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.includes('/api/v1/me/consent')) {
        return new Response(JSON.stringify({ purposes: [], records: [] }), { status: 200 })
      }
      if (url.endsWith('/api/v1/me/profile') && init?.method === 'PUT') {
        const parsed = JSON.parse(String(init.body)) as Record<string, unknown>
        sentBodies.push(parsed)
        return new Response(
          JSON.stringify({
            ...BASE_PROFILE,
            ...parsed,
            home_taluka_name: parsed.home_jurisdiction_id ? 'Mudkhed' : null,
          }),
          { status: 200 },
        )
      }
      return new Response('{}', { status: 200 })
    })

    const onSaved = vi.fn()
    render(
      <LocaleProvider>
        <ProfileScreen
          profile={BASE_PROFILE}
          jurisdictions={SAMPLE_JURISDICTIONS}
          isFirstTimeSetup={false}
          onSaved={onSaved}
        />
      </LocaleProvider>,
    )

    expect(screen.getByText(/Derived scope: Nanded, Maharashtra/i)).toBeInTheDocument()
    expect(screen.getByDisplayValue('asha.patil@example.com')).toHaveAttribute('readonly')

    // Rejects invalid PIN locally before calling network
    fireEvent.change(screen.getByLabelText(/Postal PIN code/i), { target: { value: '00001' } })
    fireEvent.click(screen.getByRole('button', { name: /Save Changes/i }))
    expect(await screen.findByText(/valid 6-digit postal PIN code/i)).toBeInTheDocument()
    expect(sentBodies).toHaveLength(0)

    // Clear all optional fields explicitly -> sends nulls
    fireEvent.click(screen.getByRole('button', { name: /Clear optional fields/i }))
    fireEvent.click(screen.getByRole('button', { name: /Save Changes/i }))

    await waitFor(() => {
      expect(sentBodies).toHaveLength(1)
    })
    expect(sentBodies[0]).toMatchObject({
      display_name: 'आशा पाटील',
      preferred_language: 'en',
      contact_phone: null,
      home_jurisdiction_id: null,
      home_locality: null,
      home_postal_code: null,
    })
    expect(onSaved).toHaveBeenCalledTimes(1)
  })

  it('migrates legacy v1 offline draft cleanly to v2 without losing existing data', () => {
    const now = 1_800_000_000_000
    const legacyV1Draft = {
      schemaVersion: 1,
      userId: 'citizen-1',
      status: 'LOCAL_DRAFT',
      title: 'Overflowing drain near bus stand',
      categoryName: 'Water Supply',
      categoryId: 'C003',
      description: 'Drain water flooded road since Tuesday morning.',
      jurisdictionId: 'jur-nanded',
      locality: 'Bus Stand',
      savedAt: new Date(now).toISOString(),
      expiresAt: new Date(now + 86_400_000).toISOString(),
    }

    const migrated = validateDraftRecord(legacyV1Draft, 'citizen-1', now + 1000)
    expect(migrated).not.toBeNull()
    expect(migrated?.schemaVersion).toBe(2)
    expect(migrated?.title).toBe('Overflowing drain near bus stand')
    expect(migrated?.incidentDate).toBe('')
    expect(migrated?.referenceNumber).toBe('')
  })

  it('uses saved home location explicitly, warns on taluka mismatch, and recovers partial attachment failures without duplicate grievance creation', async () => {
    let createCalls = 0
    let uploadAttempts = 0
    let lastCreateBody: Record<string, unknown> | null = null

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.includes('/api/v1/geocoding/search')) {
        return new Response(
          JSON.stringify({
            results: [
              {
                provider: 'nominatim',
                display_address: 'Main Bazaar Road, Mudkhed, Nanded, Maharashtra',
                locality_hint: 'Main Bazaar Road',
                latitude: 19.17,
                longitude: 77.51,
              },
            ],
          }),
          { status: 200 },
        )
      }
      if (url.endsWith('/api/v1/grievances') && init?.method === 'POST') {
        createCalls += 1
        lastCreateBody = JSON.parse(String(init.body)) as Record<string, unknown>
        return new Response(
          JSON.stringify({
            id: 'griev-rec-1',
            tracking_ref: 'LS-2026-RECOV01',
            title: lastCreateBody.title,
            description: lastCreateBody.description,
            category_id: 'C003',
            category_name: 'Water Supply',
            subcategory: 'Pipeline leakage',
            department_name: 'Water Supply Department',
            taluka_name: 'Nanded',
            locality: lastCreateBody.locality,
            canonical_status: 'SUBMITTED',
            status_label: 'Submitted',
            priority: 'HIGH',
            is_sensitive: false,
            identity_hiding: false,
            sla_days: 3,
            sla_due_at: '2026-12-10T10:00:00Z',
            created_at: '2026-12-07T10:00:00Z',
            updated_at: '2026-12-07T10:00:00Z',
            status_history: [],
            incident_date: lastCreateBody.incident_date ?? null,
            incident_duration: lastCreateBody.incident_duration ?? null,
            reference_number: lastCreateBody.reference_number ?? null,
            desired_outcome: lastCreateBody.desired_outcome ?? null,
          }),
          { status: 201 },
        )
      }
      return new Response('{}', { status: 200 })
    })

    // Mock uploadGrievanceEvidence XHR behavior through fetch isn't used for upload; spy on module if needed
    const apiMod = await import('../../services/loksunoApi')
    vi.spyOn(apiMod, 'uploadGrievanceEvidence').mockImplementation(async (_gid, file) => {
      uploadAttempts += 1
      // First file fails on first pass, succeeds on retry
      if (file.name === 'pipe-photo.png' && uploadAttempts === 1) {
        throw new apiMod.LokSunoApiError(503, 'Temporary storage upload outage')
      }
      return {
        id: `att-${uploadAttempts}`,
        grievance_id: 'griev-rec-1',
        original_filename: file.name,
        verified_mime_type: file.type,
        file_size_bytes: file.size,
        sha256: 'abc123',
        scan_status: 'QUARANTINED',
        visibility: 'OWNER_ONLY',
        exif_stripped: true,
        created_at: '2026-12-07T10:00:00Z',
      }
    })

    const onCreated = vi.fn()
    render(
      <LocaleProvider>
        <NewGrievanceScreen
          citizenUserId="citizen-1"
          profile={BASE_PROFILE}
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

    // Step 1: Fill issue details and advance to Step 2
    fireEvent.change(screen.getByLabelText(/Complaint title/i), {
      target: { value: 'Major main water supply pipe leak' },
    })
    fireEvent.change(screen.getByLabelText(/^Category/i), { target: { value: 'Water Supply' } })
    fireEvent.change(screen.getByLabelText(/Subcategory/i), { target: { value: 'C003' } })
    fireEvent.change(screen.getByLabelText(/Complaint description/i), {
      target: { value: 'Water gushing out near main gate flooding road continuously.' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }))

    // Incident location starts blank even though saved home location exists
    expect((screen.getByLabelText(/Locality \/ Area/i) as HTMLInputElement).value).toBe('')

    // Clicking explicit button populates saved home location
    fireEvent.click(screen.getByRole('button', { name: /Use my saved location/i }))
    expect((screen.getByLabelText(/Taluka/i) as HTMLSelectElement).value).toBe('jur-nanded')
    expect((screen.getByLabelText(/Locality \/ Area/i) as HTMLInputElement).value).toBe('वजिराबाद, नांदेड')

    // Forward-geocode Mudkhed address and select on map -> mismatch warning appears cleanly
    fireEvent.change(screen.getByLabelText(/Address, street, or landmark/i), {
      target: { value: 'Main Bazaar Mudkhed' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Search address/i }))
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Select on map/i })).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: /Select on map/i }))
    expect(await screen.findByText(/appears to be in Mudkhed, whereas Taluka is set to Nanded/i)).toBeInTheDocument()

    // Dismissing keeps selected taluka; confirm map pin cleanly and advance to Step 3
    fireEvent.click(screen.getByRole('button', { name: /Confirm grievance location/i }))
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }))

    // Step 3: Expand additional info + enter optional details + stage file -> advance to Step 4 Review
    fireEvent.click(screen.getByRole('button', { name: /Additional information/i }))
    fireEvent.change(screen.getByLabelText(/Incident date/i), {
      target: { value: '2026-12-01' },
    })
    fireEvent.change(screen.getByLabelText(/How long has this been happening/i), {
      target: { value: 'days_1_7' },
    })
    fireEvent.change(screen.getByLabelText(/Related application, receipt, or grievance number/i), {
      target: { value: 'WARD-REQ-42' },
    })
    fireEvent.change(screen.getByLabelText(/What would help resolve this/i), {
      target: { value: 'Replace damaged valve gasket.' },
    })

    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
    const testFile = new File([new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])], 'pipe-photo.png', {
      type: 'image/png',
    })
    fireEvent.change(fileInput, { target: { files: [testFile] } })
    await waitFor(() => {
      expect(screen.getAllByText('pipe-photo.png').length).toBeGreaterThanOrEqual(1)
    })

    fireEvent.click(screen.getByRole('button', { name: /Continue/i }))
    // Step 4 Review: Confirm and submit -> grievance created once, file fails -> enters partial recovery screen!
    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(screen.getByRole('button', { name: /Submit Grievance/i }))

    await waitFor(() => {
      expect(screen.getByText(/Grievance saved — retry failed attachment uploads/i)).toBeInTheDocument()
    })
    expect(createCalls).toBe(1)
    expect(lastCreateBody).toMatchObject({
      incident_date: '2026-12-01',
      incident_duration: 'days_1_7',
      reference_number: 'WARD-REQ-42',
      desired_outcome: 'Replace damaged valve gasket.',
    })
    expect(onCreated).not.toHaveBeenCalled()

    // Retrying attachment uploads ONLY the failed file and NEVER calls createGrievance again
    fireEvent.click(screen.getByRole('button', { name: /Retry Failed Attachment/i }))
    await waitFor(() => {
      expect(onCreated).toHaveBeenCalledTimes(1)
    })
    expect(createCalls).toBe(1)
    expect(uploadAttempts).toBe(2)
  })

  it('hydrates new optional incident details from Sahayak agent prefill', async () => {
    await publishAgentPrefillDraft({
      createdAt: '2026-12-07T09:00:00Z',
      source: 'sahayak_agent',
      userId: 'citizen-1',
      title: 'Streetlight outage in Vazirabad lane 3',
      description: 'Four LED streetlights have stopped working for two weeks causing dark stretch.',
      categoryName: 'Water Supply',
      categoryId: 'C003',
      jurisdictionId: 'jur-nanded',
      talukaName: 'Nanded',
      locality: 'Vazirabad Lane 3',
      incidentDate: '2026-11-24',
      incidentDuration: 'weeks_1_4',
      referenceNumber: 'MSEDCL-209',
      desiredOutcome: 'Replace damaged feeder switch.',
      confirmedRouting: false,
    })

    render(
      <LocaleProvider>
        <NewGrievanceScreen
          citizenUserId="citizen-1"
          categories={SAMPLE_CATEGORIES}
          jurisdictions={SAMPLE_JURISDICTIONS}
          catalogLoading={false}
          catalogError={null}
          onRetryCatalog={vi.fn()}
          onCreated={vi.fn()}
          onCancel={vi.fn()}
        />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('2026-11-24', { exact: false })).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: /Edit details/i }))
    expect((screen.getByLabelText(/Incident date/i) as HTMLInputElement).value).toBe('2026-11-24')
    expect((screen.getByLabelText(/How long has this been happening/i) as HTMLSelectElement).value).toBe('weeks_1_4')
    expect((screen.getByLabelText(/Related application, receipt, or grievance number/i) as HTMLInputElement).value).toBe('MSEDCL-209')
    expect((screen.getByLabelText(/What would help resolve this/i) as HTMLTextAreaElement).value).toBe('Replace damaged feeder switch.')
  })
})
