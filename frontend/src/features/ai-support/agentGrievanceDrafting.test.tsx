import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import * as loksunoApi from '../../services/loksunoApi'
import type { CategoryMasterItem, JurisdictionItem } from '../../types/citizen'
import { NewGrievanceScreen } from '../citizen-portal/NewGrievanceScreen'
import { CitizenSupportCompanion } from './CitizenSupportCompanion'
import * as dynamicGuideEngine from './dynamicGuideEngine'
import {
  clearAgentPrefillDraft,
  loadCitizenDraftMemory,
  saveCitizenDraftMemory,
} from './grievanceDraftBridge'

vi.mock('react-leaflet', () => ({
  MapContainer: ({ children }: { children: React.ReactNode }) => (
    <div data-testid="leaflet-map-container">{children}</div>
  ),
  TileLayer: () => <div data-testid="leaflet-tile-layer" />,
  Circle: () => <div data-testid="leaflet-circle" />,
  CircleMarker: () => <div data-testid="leaflet-marker-circle" />,
  GeoJSON: () => <div data-testid="leaflet-geojson" />,
  Popup: ({ children }: { children?: React.ReactNode }) => <div>{children}</div>,
  Marker: () => <div data-testid="leaflet-marker" />,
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

const CATEGORIES: CategoryMasterItem[] = [
  {
    category_id: 'C003',
    category_name: 'Water Supply',
    subcategory: 'Pipeline leakage',
    responsible_department_id: 'dept-water',
    responsible_department_code: 'D002',
    responsible_department_name: 'Water Supply Department',
    sla_days: 3,
    default_priority: 'HIGH',
    sensitive: false,
    identity_hiding: false,
  },
  {
    category_id: 'C009',
    category_name: 'Street Lighting and Electricity',
    subcategory: 'Streetlight not working',
    responsible_department_id: 'dept-elec',
    responsible_department_code: 'D005',
    responsible_department_name: 'Electricity Distribution Department',
    sla_days: 5,
    default_priority: 'MEDIUM',
    sensitive: false,
    identity_hiding: false,
  },
  {
    category_id: 'C010',
    category_name: 'Street Lighting and Electricity',
    subcategory: 'Exposed wire / electrical hazard',
    responsible_department_id: 'dept-elec',
    responsible_department_code: 'D005',
    responsible_department_name: 'Electricity Distribution Department',
    sla_days: 1,
    default_priority: 'CRITICAL',
    sensitive: true,
    identity_hiding: true,
  },
]

const JURISDICTIONS: JurisdictionItem[] = [
  {
    id: '00000000-0000-4000-8000-000000000101',
    jurisdiction_code: 'TALUKA-NANDED',
    name: 'Nanded',
    jurisdiction_level: 'TALUKA',
  },
  {
    id: '00000000-0000-4000-8000-000000000102',
    jurisdiction_code: 'TALUKA-MUDKHED',
    name: 'Mudkhed',
    jurisdiction_level: 'TALUKA',
  },
]

function mockCitizenSession() {
  setAuthClientForTests({
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-citizen-jwt',
          user: { id: '00000000-0000-4000-8000-000000000011', email: 'citizen@example.com' },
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

function buildApiFetchMock(options: { onCreateGrievance?: (body: Record<string, unknown>) => void } = {}) {
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (url.endsWith('/sessions')) {
      return new Response(
        JSON.stringify({
          session_id: '11111111-1111-1111-1111-111111111111',
          owner_type: 'authenticated',
          preferred_language: 'en',
          expires_at: '2026-12-03T12:00:00Z',
          messages: [],
        }),
        { status: 201 },
      )
    }
    if (url.endsWith('/messages')) {
      return new Response(
        JSON.stringify({
          message_id: '22222222-2222-2222-2222-222222222222',
          session_id: '11111111-1111-1111-1111-111111111111',
          intent: 'support.submission_guidance',
          confidence_band: 'high',
          clarification_needed: false,
          reply:
            'Sorry to hear about the fallen electric pole! Would you like me to draft this grievance?',
          language: 'en',
          citations: [],
          suggested_actions: [],
          tool_executions: [],
          emergency_bypass_triggered: false,
          handoff_recommended: false,
          trace_id: 'tr_draft',
        }),
        { status: 200 },
      )
    }
    if (url.endsWith('/api/v1/catalog/categories')) {
      return new Response(JSON.stringify(CATEGORIES), { status: 200 })
    }
    if (url.endsWith('/api/v1/catalog/jurisdictions')) {
      return new Response(JSON.stringify(JURISDICTIONS), { status: 200 })
    }
    if (url.includes('/api/v1/geocoding/reverse')) {
      return new Response(
        JSON.stringify({
          found: true,
          result: {
            provider: 'nominatim',
            display_address: 'Station Road, Vazirabad, Rui, Nanded, Maharashtra, 431602, India',
            locality_hint: 'Rui',
            latitude: 19.155,
            longitude: 77.311,
          },
        }),
        { status: 200 },
      )
    }
    if (url.endsWith('/api/v1/ai/case/drafts/prepare')) {
      return new Response(
        JSON.stringify({
          draft_id: 'dr-1',
          citizen_user_id: 'u1',
          language_code: 'en',
          title: 'Civic grievance draft',
          description: 'Hey सहायक, so the electric pole in my street has fallen.',
          suggested_category_id: 'CAT-GENERAL-01',
          suggested_subcategory: 'Civic Service Request',
          suggested_department_code: 'DEPT-GENERAL',
          suggested_priority: 'MEDIUM',
          location: { citizen_confirmed: true },
          evidence_ids: [],
          evidence_summaries: [],
          missing_info_prompts: [],
          field_states: {},
          requires_explicit_submission: true,
          is_submitted: false,
        }),
        { status: 200 },
      )
    }
    if (url.endsWith('/api/v1/grievances') && init?.method === 'POST') {
      const parsed = JSON.parse(String(init.body)) as Record<string, unknown>
      options.onCreateGrievance?.(parsed)
      return new Response(
        JSON.stringify({
          id: '00000000-0000-4000-8000-000000009991',
          tracking_ref: 'LS-2026-DRFT01',
          title: parsed.title,
          description: parsed.description,
          category_id: parsed.category_id,
          category_name: 'Electricity',
          subcategory: parsed.subcategory,
          department_name: 'MSEDCL Electrical Division',
          taluka_name: 'Nanded',
          locality: parsed.locality,
          canonical_status: 'SUBMITTED',
          status_label: 'Submitted',
          priority: 'CRITICAL',
          is_sensitive: false,
          identity_hiding: false,
          sla_days: 1,
          sla_due_at: '2026-12-03T12:00:00Z',
          created_at: '2026-12-02T21:55:00Z',
          updated_at: '2026-12-02T21:55:00Z',
          status_history: [],
        }),
        { status: 201 },
      )
    }
    return new Response('{}', { status: 200 })
  })
}

describe('LokSuno Sahayak interactive grievance pre-filling', () => {
  beforeEach(() => {
    window.localStorage.clear()
    window.sessionStorage.clear()
    clearAgentPrefillDraft()
    window.history.replaceState({}, '', '/portal?view=my_grievances')
  })

  afterEach(() => {
    cleanup()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
  })

  it('auto-fills address from live GPS when location is ON, prompts photo upload, and pre-fills Raise Grievance completely', async () => {
    mockCitizenSession()
    vi.spyOn(loksunoApi, 'uploadGrievanceEvidence').mockImplementation(async (grievanceId, file) => ({
      id: 'att-agent-1',
      grievance_id: grievanceId,
      original_filename: file.name,
      verified_mime_type: file.type || 'image/png',
      file_size_bytes: file.size,
      sha256: 'mocksha256',
      scan_status: 'QUARANTINED',
      visibility: 'OWNER_ONLY',
      exif_stripped: true,
      created_at: '2026-12-02T21:55:00Z',
    }))
    const submissions: Array<Record<string, unknown>> = []
    vi.stubGlobal('fetch', buildApiFetchMock({ onCreateGrievance: (b) => { submissions.push(b) } }))

    Object.defineProperty(navigator, 'geolocation', {
      configurable: true,
      value: {
        getCurrentPosition: vi.fn((success: PositionCallback) => {
          success({
            coords: {
              latitude: 19.155,
              longitude: 77.311,
              accuracy: 18,
              altitude: null,
              altitudeAccuracy: null,
              heading: null,
              speed: null,
              toJSON: () => ({}),
            },
            timestamp: Date.parse('2026-12-02T16:20:00Z'),
            toJSON: () => ({}),
          } as GeolocationPosition)
        }),
      },
    })

    const onNavigateRoute = vi.fn()
    const { unmount } = render(<CitizenSupportCompanion onNavigateRoute={onNavigateRoute} />)

    fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))
    fireEvent.change(screen.getByPlaceholderText('Ask LokSuno Sahayak...'), {
      target: { value: 'Hey सहायक, so the electric pole in my street has fallen.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Draft the grievance for me' })).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: 'Draft the grievance for me' }))

    // Location was ON -> auto-filled Nanded + Station Road, Vazirabad, Rui, Nanded, and stored for future needs
    await waitFor(() => {
      expect(screen.getByText(/Do you want to upload a photo\?/i)).toBeInTheDocument()
    })
    const testUserId = '00000000-0000-4000-8000-000000000011'
    expect(loadCitizenDraftMemory(testUserId)?.locality).toBe(
      'Station Road, Vazirabad, Rui, Nanded',
    )
    expect(loadCitizenDraftMemory(testUserId)?.talukaName).toBe('Nanded')
    expect(loadCitizenDraftMemory()).toBeNull()

    // User chooses Yes to upload photo -> uploads an evidence photo right in chat
    fireEvent.click(screen.getByRole('button', { name: 'Yes, upload photo' }))
    const photoInput = screen.getByLabelText('Upload grievance evidence photo')
    const samplePhoto = new File([new Uint8Array([137, 80, 78, 71])], 'pole-hazard.png', {
      type: 'image/png',
    })
    fireEvent.change(photoInput, { target: { files: [samplePhoto] } })

    expect(screen.getByText('pole-hazard.png')).toBeInTheDocument()

    // Click Fill Grievance Form -> navigates cleanly & saves prefill payload
    fireEvent.click(screen.getByRole('button', { name: 'Fill Grievance Form (1)' }))
    await waitFor(() => {
      expect(onNavigateRoute).toHaveBeenCalledWith('/portal?view=new_grievance')
    })
    unmount()

    // Render Raise Grievance form -> every field + photo + checkbox is already filled; user only submits!
    const onCreated = vi.fn()
    render(
      <LocaleProvider>
        <NewGrievanceScreen
          categories={CATEGORIES}
          jurisdictions={JURISDICTIONS}
          catalogLoading={false}
          catalogError={null}
          onRetryCatalog={vi.fn()}
          onCreated={onCreated}
          onCancel={vi.fn()}
        />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(
        screen.getByText('Dangerous fallen electric pole hazard blocking the street'),
      ).toBeInTheDocument()
    })
    expect(screen.getAllByText(/Station Road, Vazirabad, Rui, Nanded/i).length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText(/pole-hazard\.png/)).toBeInTheDocument()
    expect(screen.getByText(/Location confirmed/)).toBeInTheDocument()
    expect((screen.getByRole('checkbox') as HTMLInputElement).checked).toBe(true)

    fireEvent.click(screen.getByRole('button', { name: 'Submit Grievance' }))
    await waitFor(() => {
      expect(onCreated).toHaveBeenCalledTimes(1)
    })
    const submittedBody = submissions[0]
    expect(submittedBody).toMatchObject({
      title: 'Dangerous fallen electric pole hazard blocking the street',
      category_id: 'C010',
      subcategory: 'Exposed wire / electrical hazard',
      jurisdiction_id: '00000000-0000-4000-8000-000000000101',
      locality: 'Station Road, Vazirabad, Rui, Nanded',
      location: {
        latitude: 19.155,
        longitude: 77.311,
        location_source: 'BROWSER_GPS_CONFIRMED',
        confirmed_by_citizen: true,
      },
    })
    expect(String(submittedBody.description ?? '')).not.toContain('Hey सहायक')
    expect(String(submittedBody.description ?? '').length).toBeGreaterThanOrEqual(80)
  })

  it('asks for missing taluka & address when location is off, stores them, and reuses stored info on subsequent drafts', async () => {
    mockCitizenSession()
    vi.stubGlobal('fetch', buildApiFetchMock())
    Object.defineProperty(navigator, 'geolocation', {
      configurable: true,
      value: {
        getCurrentPosition: vi.fn((_ok: PositionCallback, err?: PositionErrorCallback) => {
          err?.({ code: 1, message: 'User denied Geolocation' } as GeolocationPositionError)
        }),
      },
    })

    const onNavigateRoute = vi.fn()
    const { unmount } = render(<CitizenSupportCompanion onNavigateRoute={onNavigateRoute} />)

    fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))
    fireEvent.change(screen.getByPlaceholderText('Ask LokSuno Sahayak...'), {
      target: { value: 'water pipe leaking near market' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Draft the grievance for me' })).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: 'Draft the grievance for me' }))

    // Asks missing Taluka first
    await waitFor(() => {
      expect(screen.getByText(/Which Taluka \/ Jurisdiction/i)).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: 'Mudkhed' }))

    // Asks missing street/ward address next
    await waitFor(() => {
      expect(screen.getByText(/Please share your street, ward, or landmark address/i)).toBeInTheDocument()
    })
    fireEvent.change(screen.getByPlaceholderText('Ask LokSuno Sahayak...'), {
      target: { value: 'Near Shivaji Chowk, Mudkhed' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    // Stores both for future needs and asks about photo upload
    await waitFor(() => {
      expect(screen.getByText(/Do you want to upload a photo\?/i)).toBeInTheDocument()
    })
    const testUserId = '00000000-0000-4000-8000-000000000011'
    expect(loadCitizenDraftMemory(testUserId)?.talukaName).toBe('Mudkhed')
    expect(loadCitizenDraftMemory(testUserId)?.locality).toBe('Near Shivaji Chowk, Mudkhed')

    // Choose No -> immediately pre-fills form
    fireEvent.click(screen.getByRole('button', { name: 'No, fill form now' }))
    await waitFor(() => {
      expect(onNavigateRoute).toHaveBeenCalledWith('/portal?view=new_grievance')
    })
    unmount()

    // Second draft later with location still OFF reuses saved Mudkhed + Near Shivaji Chowk for this user without asking again!
    saveCitizenDraftMemory(
      { talukaName: 'Mudkhed', locality: 'Near Shivaji Chowk, Mudkhed' },
      testUserId,
    )
    render(<CitizenSupportCompanion onNavigateRoute={onNavigateRoute} />)
    fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))
    fireEvent.change(screen.getByPlaceholderText('Ask LokSuno Sahayak...'), {
      target: { value: 'Draft the grievance for me: streetlight is broken' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    await waitFor(() => {
      expect(screen.getByText(/Do you want to upload a photo\?/i)).toBeInTheDocument()
    })
    expect(screen.getByText(/Near Shivaji Chowk, Mudkhed/)).toBeInTheDocument()
  })

  it('offers "Draft the grievance for me" even when AI returns support.general_help without suggested actions', async () => {
    mockCitizenSession()
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.endsWith('/sessions')) {
          return new Response(
            JSON.stringify({
              session_id: '11111111-1111-1111-1111-111111111111',
              owner_type: 'authenticated',
              preferred_language: 'en',
              expires_at: '2026-12-03T12:00:00Z',
              messages: [],
            }),
            { status: 201 },
          )
        }
        if (url.endsWith('/messages')) {
          return new Response(
            JSON.stringify({
              message_id: '22222222-2222-2222-2222-222222222222',
              session_id: '11111111-1111-1111-1111-111111111111',
              intent: 'support.general_help',
              confidence_band: 'medium',
              clarification_needed: false,
              reply:
                'I am so sorry to hear about the fallen electric pole on your street. Would you like me to draft a grievance title and description for you?',
              language: 'en',
              citations: [],
              suggested_actions: [],
              tool_executions: [],
              emergency_bypass_triggered: false,
              handoff_recommended: false,
              trace_id: 'tr_gen',
            }),
            { status: 200 },
          )
        }
        return new Response('{}', { status: 200 })
      }),
    )

    render(<CitizenSupportCompanion />)
    fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))
    fireEvent.change(screen.getByPlaceholderText('Ask LokSuno Sahayak...'), {
      target: { value: 'Hey सहायक, so the electric pole in my street has fallen.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Draft the grievance for me' })).toBeInTheDocument()
    })
  })

  it('unifies LangGraph grievance_draft seed with interactive Raise Grievance pre-filling without duplicate split buttons', async () => {
    mockCitizenSession()
    saveCitizenDraftMemory(
      {
        jurisdictionId: '00000000-0000-4000-8000-000000000101',
        talukaName: 'Nanded',
        locality: 'Shivaji Nagar, Nanded',
      },
      '00000000-0000-4000-8000-000000000011',
    )

    Object.defineProperty(navigator, 'geolocation', {
      configurable: true,
      value: {
        getCurrentPosition: vi.fn((_ok: PositionCallback, err?: PositionErrorCallback) => {
          err?.({ code: 1, message: 'Permission denied' } as GeolocationPositionError)
        }),
      },
    })

    let supportMessageCalls = 0
    const supportAuthHeaders: Array<string | null> = []
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        const method = (init?.method ?? 'GET').toUpperCase()
        if (url.endsWith('/api/v1/ai/support/sessions')) {
          const headers = new Headers(init?.headers)
          supportAuthHeaders.push(headers.get('Authorization'))
          return new Response(
            JSON.stringify({
              session_id: '11111111-1111-1111-1111-111111111111',
              owner_type: 'citizen',
              preferred_language: 'en',
              expires_at: '2026-12-03T12:00:00Z',
              messages: [],
            }),
            { status: 201 },
          )
        }
        if (url.endsWith('/messages')) {
          supportMessageCalls += 1
          const headers = new Headers(init?.headers)
          supportAuthHeaders.push(headers.get('Authorization'))
          return new Response(
            JSON.stringify({
              message_id: '33333333-3333-3333-3333-333333333333',
              session_id: '11111111-1111-1111-1111-111111111111',
              intent: 'support.submission_guidance',
              confidence_band: 'high',
              clarification_needed: false,
              reply: 'I have prepared your draft and can fill out the form for you now.',
              language: 'en',
              citations: [],
              suggested_actions: [],
              tool_executions: [],
              grievance_draft: {
                title: 'Urgent Repair Needed for Fallen Electric Pole Hazard',
                description:
                  'An electrical safety hazard has been reported in the neighborhood: fallen electric pole sparking near homes. Immediate isolation and restoration are requested.',
                category_hint: 'Street Lighting and Electricity',
                category_id: 'C010',
                category_name: 'Street Lighting and Electricity',
                subcategory: 'Exposed wire / electrical hazard',
                department_name: 'Electricity Distribution Department',
                taluka_hint: 'Nanded',
                locality: '',
              },
              emergency_bypass_triggered: false,
              handoff_recommended: false,
              trace_id: 'tr_unified',
            }),
            { status: 200 },
          )
        }
        if (url.endsWith('/api/v1/catalog/categories')) {
          return new Response(
            JSON.stringify([
              {
                category_id: 'C010',
                category_name: 'Street Lighting and Electricity',
                subcategory: 'Exposed wire / electrical hazard',
                responsible_department_name: 'Electricity Distribution Department',
                sla_days: 1,
                default_priority: 'CRITICAL',
              },
            ]),
            { status: 200 },
          )
        }
        if (url.endsWith('/api/v1/catalog/jurisdictions')) {
          return new Response(
            JSON.stringify([
              {
                id: '00000000-0000-4000-8000-000000000101',
                name: 'Nanded',
                jurisdiction_type: 'TALUKA',
              },
            ]),
            { status: 200 },
          )
        }
        if (url.endsWith('/api/v1/ai/case/draft') && method === 'POST') {
          throw new Error('Should not call extra prepareCaseDraft when LangGraph already provided a full draft')
        }
        return new Response('{}', { status: 200 })
      }),
    )

    const onNavigateRoute = vi.fn()
    const { unmount } = render(<CitizenSupportCompanion onNavigateRoute={onNavigateRoute} />)
    fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))
    fireEvent.change(screen.getByPlaceholderText('Ask LokSuno Sahayak...'), {
      target: { value: 'Electric pole fell and wires are sparking' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Draft the grievance for me' })).toBeInTheDocument()
    })
    // No duplicate split button from merge
    expect(screen.queryByRole('button', { name: 'Open Prefilled Grievance Form' })).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Draft the grievance for me' }))
    await waitFor(() => {
      expect(screen.getByText(/Do you want to upload a photo\?/i)).toBeInTheDocument()
    })
    expect(supportMessageCalls).toBe(1)
    expect(supportAuthHeaders).toEqual([
      'Bearer mock-citizen-jwt',
      'Bearer mock-citizen-jwt',
    ])

    fireEvent.click(screen.getByRole('button', { name: 'No, fill form now' }))
    await waitFor(() => {
      expect(onNavigateRoute).toHaveBeenCalledWith('/portal?view=new_grievance')
    })

    unmount()
    render(
      <LocaleProvider>
        <NewGrievanceScreen
          categories={CATEGORIES}
          jurisdictions={JURISDICTIONS}
          catalogLoading={false}
          catalogError={null}
          onRetryCatalog={vi.fn()}
          onCreated={vi.fn()}
          onCancel={vi.fn()}
        />
      </LocaleProvider>,
    )
    await waitFor(() => {
      expect(
        screen.getByText('Urgent Repair Needed for Fallen Electric Pole Hazard'),
      ).toBeInTheDocument()
    })
    expect(screen.getByText(/Shivaji Nagar, Nanded/i)).toBeInTheDocument()
  })

  it('runs grouped Q&A, uses live location, suppresses button spotlights, and prefills in place when already on new_grievance', async () => {
    mockCitizenSession()
    window.history.replaceState({}, '', '/portal?view=new_grievance')

    const guideSpy = vi.spyOn(dynamicGuideEngine, 'executeDynamicGuideAction')
    Object.defineProperty(navigator, 'geolocation', {
      configurable: true,
      value: {
        getCurrentPosition: vi.fn((success: PositionCallback) => {
          success({
            coords: {
              latitude: 19.155,
              longitude: 77.311,
              accuracy: 15,
              altitude: null,
              altitudeAccuracy: null,
              heading: null,
              speed: null,
              toJSON: () => ({}),
            },
            timestamp: Date.parse('2026-12-06T10:00:00Z'),
            toJSON: () => ({}),
          } as GeolocationPosition)
        }),
      },
    })

    const apiFetch = buildApiFetchMock()
    let messageCallCount = 0
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        if (url.endsWith('/messages')) {
          messageCallCount += 1
          if (messageCallCount === 1) {
            return new Response(
              JSON.stringify({
                message_id: 'msg-qa-1',
                session_id: '11111111-1111-1111-1111-111111111111',
                intent: 'support.submission_guidance',
                confidence_band: 'high',
                clarification_needed: true,
                reply:
                  'I can help draft that. Please share: (1) Since when is water supply limited and how many houses are affected? (2) Can I check your live location or tell me your Taluka and street?',
                language: 'en',
                citations: [],
                suggested_actions: [],
                tool_executions: [],
                dynamic_guide_action: null,
                draft_state: {
                  active: true,
                  stage: 'gathering_info',
                  qa_rounds: 1,
                  category_id: 'C003',
                  category_name: 'Water Supply',
                  subcategory: 'Pipeline leakage',
                  department_name: 'Water Supply Department',
                  jurisdiction_id: '',
                  taluka_name: '',
                  locality: '',
                  missing_fields: ['duration', 'affected_scope', 'taluka', 'locality', 'gps_consent'],
                  known_facts: { issue: 'Limited water supply at residence' },
                },
                client_action: 'none',
                emergency_bypass_triggered: false,
                handoff_recommended: false,
                trace_id: 'tr_qa_1',
              }),
              { status: 200 },
            )
          }
          return new Response(
            JSON.stringify({
              message_id: 'msg-qa-2',
              session_id: '11111111-1111-1111-1111-111111111111',
              intent: 'support.submission_guidance',
              confidence_band: 'high',
              clarification_needed: false,
              reply: 'I have filled your Water Supply grievance draft right here for review.',
              language: 'en',
              citations: [],
              suggested_actions: [],
              tool_executions: [],
              dynamic_guide_action: null,
              draft_state: {
                active: false,
                stage: 'ready_to_prefill',
                qa_rounds: 2,
                category_id: 'C003',
                category_name: 'Water Supply',
                subcategory: 'Pipeline leakage',
                department_name: 'Water Supply Department',
                jurisdiction_id: '00000000-0000-4000-8000-000000000101',
                taluka_name: 'Nanded',
                locality: 'Station Road, Vazirabad, Rui, Nanded',
                missing_fields: [],
                known_facts: {
                  issue: 'Limited water supply at residence',
                  duration: '10 days',
                },
              },
              client_action: 'prefill_grievance_form',
              grievance_draft: {
                title: 'Severe limited water supply at residence near Station Road',
                description:
                  'Citizen reports severely restricted household water supply for the past 10 days near Station Road, Vazirabad, Nanded. Urgent inspection and restoration by Water Supply Department is requested.',
                category_id: 'C003',
                category_name: 'Water Supply',
                subcategory: 'Pipeline leakage',
                department_name: 'Water Supply Department',
                jurisdiction_id: '00000000-0000-4000-8000-000000000101',
                taluka_name: 'Nanded',
                locality: 'Station Road, Vazirabad, Rui, Nanded',
                ready_to_prefill: true,
              },
              emergency_bypass_triggered: false,
              handoff_recommended: false,
              trace_id: 'tr_qa_2',
            }),
            { status: 200 },
          )
        }
        return apiFetch(input, init)
      }),
    )

    const onNavigateRoute = vi.fn()
    render(
      <LocaleProvider>
        <NewGrievanceScreen
          categories={CATEGORIES}
          jurisdictions={JURISDICTIONS}
          catalogLoading={false}
          catalogError={null}
          onRetryCatalog={vi.fn()}
          onCreated={vi.fn()}
          onCancel={vi.fn()}
        />
        <CitizenSupportCompanion onNavigateRoute={onNavigateRoute} />
      </LocaleProvider>,
    )

    fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))
    fireEvent.change(screen.getByPlaceholderText('Ask LokSuno Sahayak...'), {
      target: {
        value: 'Can you help me drafting a grievance form since my house has limited water supply?',
      },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Use Live Location' })).toBeInTheDocument()
    })
    // No button-by-button spotlight during drafting Q&A
    expect(guideSpy).not.toHaveBeenCalled()

    // Citizen clicks "Use Live Location" -> deterministically resolves GPS + pre-fills form in place
    fireEvent.click(screen.getByRole('button', { name: 'Use Live Location' }))

    await waitFor(() => {
      expect(
        screen.getByText('Severe limited water supply at residence near Station Road'),
      ).toBeInTheDocument()
    })
    expect(screen.getAllByText(/Station Road, Vazirabad, Rui, Nanded/i).length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText(/Location confirmed/)).toBeInTheDocument()
    expect((screen.getByRole('checkbox') as HTMLInputElement).checked).toBe(true)
    // Already on new_grievance -> must NOT redirect/reload away, and must NOT run UI spotlight tour
    expect(onNavigateRoute).not.toHaveBeenCalled()
    expect(guideSpy).not.toHaveBeenCalled()
  })

  it('waits on location permission denial, reminds citizen, and never fills placeholder "Current GPS Location" into Locality', async () => {
    mockCitizenSession()
    window.history.replaceState({}, '', '/portal?view=new_grievance')

    Object.defineProperty(navigator, 'geolocation', {
      configurable: true,
      value: {
        getCurrentPosition: vi.fn((_ok: PositionCallback, err?: PositionErrorCallback) => {
          err?.({ code: 1, message: 'User denied Geolocation' } as GeolocationPositionError)
        }),
      },
    })

    const apiFetch = buildApiFetchMock()
    const capturedBodies: Array<Record<string, unknown>> = []
    let msgIdx = 0
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        if (url.endsWith('/messages')) {
          msgIdx += 1
          if (typeof init?.body === 'string') {
            capturedBodies.push(JSON.parse(init.body) as Record<string, unknown>)
          }
          if (msgIdx === 1) {
            return new Response(
              JSON.stringify({
                message_id: 'msg-loc-ask',
                session_id: '11111111-1111-1111-1111-111111111111',
                intent: 'support.submission_guidance',
                confidence_band: 'high',
                clarification_needed: true,
                reply: 'Checking your live location permission now...',
                language: 'en',
                citations: [],
                suggested_actions: [],
                tool_executions: [{ tool_name: 'request_user_location', status: 'succeeded', duration_ms: 2 }],
                dynamic_guide_action: null,
                draft_state: {
                  active: true,
                  stage: 'gathering_info',
                  qa_rounds: 1,
                  category_id: 'C003',
                  category_name: 'Water Supply',
                  subcategory: 'Pipeline leakage',
                  department_name: 'Water Supply Department',
                  jurisdiction_id: '',
                  taluka_name: '',
                  locality: '',
                  missing_fields: ['locality', 'gps_consent'],
                  known_facts: { issue: 'Limited water supply' },
                },
                client_action: 'request_live_location',
                emergency_bypass_triggered: false,
                handoff_recommended: false,
                trace_id: 'tr_loc_1',
              }),
              { status: 200 },
            )
          }
          return new Response(
            JSON.stringify({
              message_id: 'msg-loc-denied',
              session_id: '11111111-1111-1111-1111-111111111111',
              intent: 'support.submission_guidance',
              confidence_band: 'high',
              clarification_needed: false,
              reply:
                'You rejected location access, so I left the Locality / Area field blank for you to fill manually.',
              language: 'en',
              citations: [],
              suggested_actions: [],
              tool_executions: [],
              dynamic_guide_action: null,
              draft_state: {
                active: false,
                stage: 'ready_to_prefill',
                qa_rounds: 2,
                category_id: 'C003',
                category_name: 'Water Supply',
                subcategory: 'Pipeline leakage',
                department_name: 'Water Supply Department',
                jurisdiction_id: '00000000-0000-4000-8000-000000000101',
                taluka_name: 'Nanded',
                locality: '',
                missing_fields: [],
                known_facts: { issue: 'Limited water supply' },
              },
              client_action: 'prefill_grievance_form',
              grievance_draft: {
                title: 'Irregular household water supply complaint',
                description:
                  'Citizen reports irregular household water supply. Location permission was denied so street locality is left for manual entry.',
                category_id: 'C003',
                category_name: 'Water Supply',
                subcategory: 'Pipeline leakage',
                department_name: 'Water Supply Department',
                jurisdiction_id: '00000000-0000-4000-8000-000000000101',
                taluka_name: 'Nanded',
                // Deliberately pass placeholder string to ensure frontend sanitizer blocks it too!
                locality: 'Current GPS Location',
                ready_to_prefill: true,
              },
              emergency_bypass_triggered: false,
              handoff_recommended: false,
              trace_id: 'tr_loc_2',
            }),
            { status: 200 },
          )
        }
        return apiFetch(input, init)
      }),
    )

    render(
      <LocaleProvider>
        <NewGrievanceScreen
          categories={CATEGORIES}
          jurisdictions={JURISDICTIONS}
          catalogLoading={false}
          catalogError={null}
          onRetryCatalog={vi.fn()}
          onCreated={vi.fn()}
          onCancel={vi.fn()}
        />
        <CitizenSupportCompanion />
      </LocaleProvider>,
    )

    fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))
    fireEvent.change(screen.getByPlaceholderText('Ask LokSuno Sahayak...'), {
      target: { value: 'Draft my water grievance using my current location' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    await waitFor(() => {
      expect(
        screen.getByText(/Locality \/ Area was not filled automatically — please fill it manually/i),
      ).toBeInTheDocument()
    })

    // Backend follow-up must report gps_available: false when citizen rejected location permission
    expect(capturedBodies.length).toBeGreaterThanOrEqual(2)
    expect((capturedBodies[1].client_context as Record<string, unknown>)?.gps_available).toBe(false)

    // Missing locality automatically lands citizen on Step 2 (Locality input MUST stay blank, NEVER "Current GPS Location")
    const localityInput = screen.getByLabelText(/Locality \/ Area/i) as HTMLInputElement
    expect(localityInput.value).toBe('')

    fireEvent.click(screen.getByRole('button', { name: /Issue & Category/i }))
    expect(screen.getByDisplayValue('Irregular household water supply complaint')).toBeInTheDocument()

    // Sahayak remains open so voice playback is not cut off after prefill
    expect(
      screen.getByRole('button', { name: /Close LokSuno Support Assistant/i }),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/You rejected location access, so I left the Locality \/ Area field blank/i),
    ).toBeInTheDocument()
  })

  it('uploads multiple images via Sahayak chat and places them automatically into NewGrievanceScreen evidence', async () => {
    let attachmentRequestCount = 0
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        if (url.endsWith('/api/v1/categories')) {
          return new Response(JSON.stringify(CATEGORIES), { status: 200 })
        }
        if (url.endsWith('/api/v1/jurisdictions')) {
          return new Response(JSON.stringify(JURISDICTIONS), { status: 200 })
        }
        if (url.endsWith('/api/v1/ai/support/sessions')) {
          return new Response(
            JSON.stringify({
              session_id: 'sess-att-1',
              owner_type: 'anonymous',
              preferred_language: 'en',
              expires_at: '2026-12-03T00:00:00Z',
              messages: [],
            }),
            { status: 201 },
          )
        }
        if (url.endsWith('/messages/with-attachments')) {
          attachmentRequestCount += 1
          const form = init?.body as FormData
          const files = form.getAll('files') as File[]
          expect(files.map((f) => f.name)).toEqual(['pipe-1.png', 'pipe-2.png'])
          return new Response(
            JSON.stringify({
              message_id: 'msg-att-1',
              session_id: 'sess-att-1',
              intent: 'support.submission_guidance',
              confidence_band: 'high',
              clarification_needed: false,
              reply: 'I inspected both uploaded water pipe photos and drafted your grievance.',
              language: 'en',
              citations: [],
              suggested_actions: [],
              tool_executions: [],
              draft_state: {
                active: false,
                stage: 'ready_to_prefill',
                qa_rounds: 1,
                category_id: 'C003',
                category_name: 'Water Supply',
                taluka_name: 'Nanded',
                locality: 'Vazirabad Ward 4',
                missing_fields: [],
                known_facts: {},
              },
              client_action: 'prefill_grievance_form',
              attach_uploaded_files_to_form: true,
              attachments: [
                {
                  attachment_id: 'att-1',
                  filename: 'pipe-1.png',
                  mime_type: 'image/png',
                  size_bytes: 4,
                  file_kind: 'image',
                  analysis_status: 'analyzed',
                  attachment_purpose: 'complaint_evidence',
                  attachable_to_form: true,
                  extracted_tracking_refs: [],
                  summary_text: 'Broken water pipe joint',
                },
                {
                  attachment_id: 'att-2',
                  filename: 'pipe-2.png',
                  mime_type: 'image/png',
                  size_bytes: 4,
                  file_kind: 'image',
                  analysis_status: 'analyzed',
                  attachment_purpose: 'complaint_evidence',
                  attachable_to_form: true,
                  extracted_tracking_refs: [],
                  summary_text: 'Flooded street corner',
                },
              ],
              grievance_draft: {
                title: 'Broken municipal water pipe flooding Vazirabad lane',
                description:
                  'Visual evidence confirms a broken water pipeline joint leaking continuously in Vazirabad Ward 4, Nanded.',
                category_id: 'C003',
                category_name: 'Water Supply',
                department_name: 'Water Works',
                jurisdiction_id: '00000000-0000-4000-8000-000000000101',
                taluka_name: 'Nanded',
                locality: 'Vazirabad Ward 4',
                ready_to_prefill: true,
              },
              emergency_bypass_triggered: false,
              handoff_recommended: false,
              fallback_used: false,
              trace_id: 'tr-att-1',
            }),
            { status: 200 },
          )
        }
        return new Response(JSON.stringify({}), { status: 404 })
      }),
    )

    render(
      <LocaleProvider>
        <NewGrievanceScreen
          categories={CATEGORIES}
          jurisdictions={JURISDICTIONS}
          catalogLoading={false}
          catalogError={null}
          onRetryCatalog={vi.fn()}
          onCreated={vi.fn()}
          onCancel={vi.fn()}
        />
        <CitizenSupportCompanion />
      </LocaleProvider>,
    )

    fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))
    const fileInput = screen.getByLabelText('Attach photos or PDF documents')
    const img1 = new File([new Uint8Array([137, 80, 78, 71])], 'pipe-1.png', { type: 'image/png' })
    const img2 = new File([new Uint8Array([137, 80, 78, 71])], 'pipe-2.png', { type: 'image/png' })
    fireEvent.change(fileInput, { target: { files: [img1, img2] } })

    expect(screen.getByLabelText('Selected attachments')).toBeInTheDocument()
    fireEvent.change(screen.getByPlaceholderText('Ask LokSuno Sahayak...'), {
      target: { value: 'Draft my grievance using these 2 photos' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    await waitFor(() => {
      expect(attachmentRequestCount).toBe(1)
      expect(
        screen.getByText('Broken municipal water pipe flooding Vazirabad lane'),
      ).toBeInTheDocument()
    })

    // Both photos appear automatically in Review & Step 3 Evidence Attachments!
    expect(screen.getAllByText(/pipe-1\.png/).length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText(/pipe-2\.png/).length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText(/automatically attached 2 file\(s\)/i)).toBeInTheDocument()
  })

  it('supports attaching a receipt PDF for status query without auto-attaching to form and warns on failed attachments', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.endsWith('/api/v1/categories')) {
          return new Response(JSON.stringify(CATEGORIES), { status: 200 })
        }
        if (url.endsWith('/api/v1/jurisdictions')) {
          return new Response(JSON.stringify(JURISDICTIONS), { status: 200 })
        }
        if (url.endsWith('/api/v1/ai/support/sessions')) {
          return new Response(
            JSON.stringify({
              session_id: 'sess-pdf-1',
              owner_type: 'anonymous',
              preferred_language: 'en',
              expires_at: '2026-12-03T00:00:00Z',
              messages: [],
            }),
            { status: 201 },
          )
        }
        if (url.endsWith('/messages/with-attachments')) {
          return new Response(
            JSON.stringify({
              message_id: 'msg-pdf-1',
              session_id: 'sess-pdf-1',
              intent: 'support.personal_grievance_status',
              confidence_band: 'high',
              clarification_needed: false,
              reply: '• LS-2026-0101 (Water pipeline leakage): Status In Progress, Department: Water Works.',
              language: 'en',
              citations: [],
              suggested_actions: [],
              tool_executions: [],
              client_action: 'none',
              attach_uploaded_files_to_form: false,
              attachments: [
                {
                  attachment_id: 'att-pdf',
                  filename: 'receipt_LS-2026-0101.pdf',
                  mime_type: 'application/pdf',
                  size_bytes: 200,
                  file_kind: 'pdf',
                  analysis_status: 'analyzed',
                  attachment_purpose: 'receipt_status',
                  attachable_to_form: false,
                  extracted_tracking_refs: ['LS-2026-0101'],
                  summary_text: 'Detected LS-2026-0101',
                },
              ],
              emergency_bypass_triggered: false,
              handoff_recommended: false,
              fallback_used: false,
              trace_id: 'tr-pdf-1',
            }),
            { status: 200 },
          )
        }
        return new Response(JSON.stringify({}), { status: 404 })
      }),
    )

    render(
      <LocaleProvider>
        <CitizenSupportCompanion />
      </LocaleProvider>,
    )

    fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))
    const fileInput = screen.getByLabelText('Attach photos or PDF documents')
    const badTxt = new File(['hello'], 'notes.txt', { type: 'text/plain' })
    const pdfFile = new File(['%PDF-1.4 LS-2026-0101'], 'receipt_LS-2026-0101.pdf', {
      type: 'application/pdf',
    })
    fireEvent.change(fileInput, { target: { files: [badTxt, pdfFile] } })

    // Invalid file surfaces immediate honest warning while keeping valid PDF staged
    expect(screen.getByRole('alert')).toHaveTextContent(/notes\.txt/i)
    expect(screen.getByText('receipt_LS-2026-0101.pdf')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => {
      expect(screen.getByText(/LS-2026-0101.*Status In Progress/i)).toBeInTheDocument()
    })
  })

  it('prefills Section 3 timing, duration, prior reference, and desired outcome from Sahayak draft into NewGrievanceScreen', async () => {
    mockCitizenSession()
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.endsWith('/api/v1/categories')) {
          return new Response(JSON.stringify(CATEGORIES), { status: 200 })
        }
        if (url.endsWith('/api/v1/jurisdictions')) {
          return new Response(JSON.stringify(JURISDICTIONS), { status: 200 })
        }
        if (url.endsWith('/api/v1/ai/support/sessions')) {
          return new Response(
            JSON.stringify({
              session_id: 'sess-sec3',
              owner_type: 'citizen',
              preferred_language: 'en',
              expires_at: '2026-12-10T23:59:00Z',
              messages: [],
            }),
            { status: 201 },
          )
        }
        if (url.endsWith('/messages')) {
          return new Response(
            JSON.stringify({
              message_id: 'msg-sec3',
              session_id: 'sess-sec3',
              intent: 'support.submission_guidance',
              confidence_band: 'high',
              clarification_needed: false,
              reply: 'Prepared your complete water leakage draft.',
              language: 'en',
              citations: [],
              suggested_actions: [],
              tool_executions: [],
              client_action: 'prefill_grievance_form',
              attach_uploaded_files_to_form: false,
              attachments: [],
              grievance_draft: {
                title: 'Drinking water supply pipeline leaking near Vazirabad',
                description:
                  'A municipal drinking water pipeline has been leaking near Railway Station Road, Vazirabad for 2 days, causing water wastage.',
                category_id: 'C003',
                category_name: 'Water Supply',
                department_name: 'Water Supply Department',
                jurisdiction_id: '00000000-0000-4000-8000-000000000101',
                taluka_name: 'Nanded',
                locality: 'Railway Station Road, Vazirabad',
                incident_date: '2026-12-08',
                incident_duration: 'days_1_7',
                reference_number: 'WARD-REQ-204',
                desired_outcome: 'Inspect and repair the leaking supply valve',
                ready_to_prefill: true,
              },
              emergency_bypass_triggered: false,
              handoff_recommended: false,
              fallback_used: false,
              trace_id: 'tr-sec3',
            }),
            { status: 200 },
          )
        }
        return new Response(JSON.stringify({}), { status: 404 })
      }),
    )

    render(
      <LocaleProvider>
        <NewGrievanceScreen
          categories={CATEGORIES}
          jurisdictions={JURISDICTIONS}
          catalogLoading={false}
          catalogError={null}
          onRetryCatalog={vi.fn()}
          onCreated={vi.fn()}
          onCancel={vi.fn()}
        />
        <CitizenSupportCompanion />
      </LocaleProvider>,
    )

    fireEvent.click(screen.getByRole('button', { name: /Open LokSuno Support Assistant/i }))
    fireEvent.change(screen.getByPlaceholderText('Ask LokSuno Sahayak...'), {
      target: { value: 'Water pipe leaking for 2 days near Vazirabad' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    await waitFor(() => {
      expect(screen.getAllByText(/2026-12-08/).length).toBeGreaterThanOrEqual(1)
    })
    fireEvent.click(screen.getByRole('button', { name: /Edit details/i }))
    expect(screen.getByDisplayValue('2026-12-08')).toBeInTheDocument()
    expect(screen.getByDisplayValue('WARD-REQ-204')).toBeInTheDocument()
    expect(
      screen.getByDisplayValue('Inspect and repair the leaking supply valve'),
    ).toBeInTheDocument()
    const durationSelect = screen.getByLabelText(/How long has this been happening/i) as HTMLSelectElement
    expect(durationSelect.value).toBe('days_1_7')
  })
})
