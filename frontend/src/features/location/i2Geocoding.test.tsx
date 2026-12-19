import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import type { CategoryMasterItem, JurisdictionItem } from '../../types/citizen'
import { NewGrievanceScreen } from '../citizen-portal/NewGrievanceScreen'
import { buildGrievanceLocationSubmission } from './location-service'
import { locationReducer, INITIAL_LOCATION_STATE } from './locationReducer'

let latestMapClickHandler: ((e: { latlng: { lat: number; lng: number } }) => void) | undefined

vi.mock('react-leaflet', () => ({
  MapContainer: ({ children, center }: { children: React.ReactNode; center: [number, number] }) => (
    <div data-testid="leaflet-map-container" data-center={`${center[0]},${center[1]}`}>
      {children}
      <button
        type="button"
        data-testid="leaflet-map-click-surface"
        onClick={() => latestMapClickHandler?.({ latlng: { lat: 19.153111, lng: 77.319444 } })}
      >
        MovePin
      </button>
      <div className="leaflet-control-attribution">
        <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors
      </div>
    </div>
  ),
  TileLayer: ({ url }: { url: string }) => <div data-testid="leaflet-tile-layer" data-url={url} />,
  Circle: () => <div data-testid="leaflet-circle" />,
  CircleMarker: () => <div data-testid="leaflet-overlay-marker" />,
  GeoJSON: () => <div data-testid="leaflet-geojson" />,
  Popup: ({ children }: { children?: React.ReactNode }) => <div data-testid="leaflet-popup">{children}</div>,
  Marker: ({ position }: { position: [number, number] }) => (
    <div data-testid="leaflet-marker" data-position={`${position[0]},${position[1]}`} />
  ),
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
  useMapEvents: (handlers: { click?: (e: { latlng: { lat: number; lng: number } }) => void }) => {
    latestMapClickHandler = handlers.click
    return {
      getZoom: () => 16,
      getBounds: () => ({
        getNorth: () => 19.3,
        getSouth: () => 19.0,
        getEast: () => 77.5,
        getWest: () => 77.1,
      }),
    }
  },
}))

const SAMPLE_CATEGORIES: CategoryMasterItem[] = [
  {
    category_id: 'C001',
    category_name: 'Water Supply',
    subcategory: 'Pipe leakage',
    responsible_department_id: 'dept-1',
    responsible_department_code: 'D001',
    responsible_department_name: 'Water Supply Department',
    sla_days: 3,
    default_priority: 'HIGH',
    sensitive: false,
    identity_hiding: false,
  },
]

const SAMPLE_JURISDICTIONS: JurisdictionItem[] = [
  {
    id: '00000000-0000-4000-8000-000000000101',
    jurisdiction_code: 'TALUKA-NANDED',
    name: 'Nanded',
    jurisdiction_level: 'TALUKA',
  },
]

function setupSignedInAuth() {
  setAuthClientForTests({
    getSession: async () => ({
      data: {
        session: {
          access_token: 'fake-token',
          user: { id: 'u-i2', email: 'citizen@example.org' },
        },
      },
      error: null,
    }),
    onAuthStateChange: () => ({ data: { subscription: { unsubscribe: vi.fn() } } }),
    signInWithOtp: vi.fn(),
    signOut: vi.fn(),
    verifyOtp: vi.fn(),
    exchangeCodeForSession: vi.fn(),
  } as never)
}

describe('LokSuno I2 Geocoding Provider Integration & Address Search', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    setAuthClientForTests(null)
    window.localStorage.clear()
  })

  it('keeps location_source honest by preserving searched and manual map pins without claiming BROWSER_GPS_CONFIRMED', () => {
    const selected = locationReducer(INITIAL_LOCATION_STATE, {
      type: 'SELECT_GEOCODED_LOCATION',
      coords: { lat: 19.1523, lng: 77.3189 },
      displayAddress: 'Vazirabad, Nanded',
    })
    expect(selected.selectionOrigin).toBe('geocoded_search')
    expect(selected.consentGranted).toBe(false)

    const confirmedSearch = locationReducer(selected, { type: 'CONFIRM_PIN' })
    expect(buildGrievanceLocationSubmission(confirmedSearch)).toEqual({
      latitude: 19.1523,
      longitude: 77.3189,
      accuracy_metres: null,
      location_source: 'GEOCODED_SEARCH_CONFIRMED',
      consent_granted: false,
      confirmed_by_citizen: true,
      captured_at: null,
    })

    const moved = locationReducer(selected, {
      type: 'MOVE_PIN',
      coords: { lat: 19.1531, lng: 77.3194 },
    })
    expect(moved.selectionOrigin).toBe('manual_map_pin')
    expect(moved.consentGranted).toBe(false)

    const confirmedManual = locationReducer(moved, { type: 'CONFIRM_PIN' })
    expect(confirmedManual.status).toBe('pin_confirmed')
    // BL-06 fix: manual map pins persist with MANUAL_MAP_PIN_CONFIRMED and never spoof GPS consent
    expect(buildGrievanceLocationSubmission(confirmedManual)).toEqual({
      latitude: 19.1531,
      longitude: 77.3194,
      accuracy_metres: null,
      location_source: 'MANUAL_MAP_PIN_CONFIRMED',
      consent_granted: false,
      confirmed_by_citizen: true,
      captured_at: null,
    })

    // GPS provenance still requires explicit consentGranted: true
    expect(
      buildGrievanceLocationSubmission({
        ...confirmedManual,
        selectionOrigin: 'browser_gps',
        consentGranted: false,
      }),
    ).toBeNull()
  })

  it('requires explicit search/reverse actions, never auto-replaces locality, and submits honestly without blocking manual fallback', async () => {
    setupSignedInAuth()
    const geocodeUrls: string[] = []
    const submittedPayloads: Record<string, unknown>[] = []
    let mode: 'normal' | 'empty' | 'rate_limit' = 'normal'

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.includes('/api/v1/geocoding/search')) {
        geocodeUrls.push(url)
        if (mode === 'rate_limit') {
          return new Response(
            JSON.stringify({ detail: 'Location lookup rate limit reached. Please wait a moment.' }),
            { status: 429 },
          )
        }
        if (mode === 'empty') {
          return new Response(
            JSON.stringify({ provider: 'nominatim', query: 'Unknown', cached: false, results: [] }),
            { status: 200 },
          )
        }
        return new Response(
          JSON.stringify({
            provider: 'nominatim',
            query: 'Vazirabad Nanded',
            cached: false,
            results: [
              {
                provider: 'nominatim',
                display_address: 'Vazirabad, Nanded, Maharashtra, India',
                locality_hint: 'Vazirabad, Nanded',
                latitude: 19.1523,
                longitude: 77.3189,
                bounding_box: [19.145, 19.16, 77.31, 77.326],
                place_type: 'place/neighbourhood',
                importance: 0.41,
              },
            ],
          }),
          { status: 200 },
        )
      }
      if (url.includes('/api/v1/geocoding/reverse')) {
        geocodeUrls.push(url)
        return new Response(
          JSON.stringify({
            provider: 'nominatim',
            latitude: 19.153111,
            longitude: 77.319444,
            cached: false,
            found: true,
            result: {
              provider: 'nominatim',
              display_address: 'Station Road, Vazirabad, Nanded',
              locality_hint: 'Station Road, Vazirabad',
              latitude: 19.153111,
              longitude: 77.319444,
              bounding_box: null,
              place_type: 'highway/primary',
              importance: null,
            },
            disclaimer: 'Approximate.',
          }),
          { status: 200 },
        )
      }
      if (url.endsWith('/api/v1/grievances') && init?.method === 'POST') {
        const body = JSON.parse(String(init.body)) as Record<string, unknown>
        submittedPayloads.push(body)
        return new Response(
          JSON.stringify({
            id: 'g-i2-1',
            tracking_ref: 'LS-2026-I201',
            title: body.title,
            description: body.description,
            category_id: 'C001',
            category_name: 'Water Supply',
            subcategory: 'Pipe leakage',
            department_name: 'Water Supply Department',
            taluka_name: 'Nanded',
            locality: body.locality,
            canonical_status: 'SUBMITTED',
            status_label: 'Submitted',
            priority: 'HIGH',
            is_sensitive: false,
            identity_hiding: false,
            sla_days: 3,
            sla_due_at: '2026-12-03T10:00:00Z',
            created_at: '2026-11-29T10:00:00Z',
            updated_at: '2026-11-29T10:00:00Z',
            status_history: [],
          }),
          { status: 201 },
        )
      }
      return new Response('{}', { status: 404 })
    })

    const onCreated = vi.fn()
    render(
      <LocaleProvider isAuthenticated={false}>
        <NewGrievanceScreen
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

    // Navigate to Step 2 (Incident Location) to enter locality and run geocoding
    fireEvent.click(screen.getByRole('button', { name: /Incident Location/i }))

    // Citizen enters manual locality first
    const localityInput = screen.getByLabelText(/Locality \/ Area/i) as HTMLInputElement
    fireEvent.change(localityInput, { target: { value: 'Old Mondha Lane' } })

    // Typing in the address search field MUST make zero API calls (no autocomplete!)
    const searchInput = screen.getByLabelText('Address, street, or landmark')
    fireEvent.change(searchInput, { target: { value: 'Vazirabad Nanded' } })
    expect(geocodeUrls).toHaveLength(0)

    // PII query containing email blocked locally without hitting provider
    fireEvent.change(searchInput, { target: { value: 'citizen@gmail.com Nanded' } })
    fireEvent.click(screen.getByRole('button', { name: 'Search address' }))
    expect(screen.getByRole('alert')).toHaveTextContent('Enter at least 3 characters')
    expect(geocodeUrls).toHaveLength(0)

    // Empty result feedback
    mode = 'empty'
    fireEvent.change(searchInput, { target: { value: 'Vazirabad Nanded' } })
    fireEvent.click(screen.getByRole('button', { name: 'Search address' }))
    await waitFor(() => {
      expect(screen.getByText(/No matching locations found/i)).toBeInTheDocument()
    })

    // Rate limit feedback never blocks manual form
    mode = 'rate_limit'
    fireEvent.click(screen.getByRole('button', { name: 'Search address' }))
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('rate limit reached')
    })

    // Successful forward search -> select result on map -> adjust pin (no auto reverse call!)
    mode = 'normal'
    fireEvent.click(screen.getByRole('button', { name: 'Search address' }))
    await waitFor(() => {
      expect(screen.getByText('Vazirabad, Nanded, Maharashtra, India')).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: 'Select on map' }))
    expect(screen.getByTestId('leaflet-marker')).toHaveAttribute('data-position', '19.1523,77.3189')
    expect(screen.getByText('Address search pin (approximate)')).toBeInTheDocument()

    // Moving pin does NOT fire reverse geocoding automatically
    const callCountBeforeMove = geocodeUrls.length
    fireEvent.click(screen.getByTestId('leaflet-map-click-surface'))
    expect(screen.getByTestId('leaflet-marker')).toHaveAttribute('data-position', '19.153111,77.319444')
    expect(geocodeUrls).toHaveLength(callCountBeforeMove)

    // Explicit reverse geocode suggestion preserves manual locality until citizen explicitly applies it
    fireEvent.click(screen.getByRole('button', { name: 'Find nearby address' }))
    await waitFor(() => {
      expect(screen.getByText('Station Road, Vazirabad, Nanded')).toBeInTheDocument()
    })
    expect(localityInput.value).toBe('Old Mondha Lane')

    // Explicitly apply suggested locality + confirm map location + submit
    fireEvent.click(screen.getAllByRole('button', { name: 'Use in Locality / Area' })[1])
    expect(localityInput.value).toBe('Station Road, Vazirabad')

    fireEvent.click(screen.getByRole('button', { name: 'Confirm grievance location' }))
    expect(screen.getByText('Location confirmed')).toBeInTheDocument()

    // Select Taluka in Step 2 then complete Step 1 -> Step 2 -> Step 3 -> Step 4
    fireEvent.change(screen.getByLabelText(/^Taluka/i), {
      target: { value: '00000000-0000-4000-8000-000000000101' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Issue & Category/i }))
    fireEvent.change(screen.getByLabelText(/Complaint title/i), {
      target: { value: 'Water main leakage near Station Road' },
    })
    fireEvent.change(screen.getByLabelText(/^Category/i), { target: { value: 'Water Supply' } })
    fireEvent.change(screen.getByLabelText(/^Subcategory/i), { target: { value: 'C001' } })
    fireEvent.change(screen.getByLabelText(/Complaint description/i), {
      target: { value: 'Continuous water leakage observed along Station Road corner.' },
    })
    fireEvent.click(screen.getByRole('button', { name: /→ Continue/ }))
    fireEvent.click(screen.getByRole('button', { name: /→ Continue/ }))
    fireEvent.click(screen.getByRole('button', { name: /→ Continue/ }))
    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(screen.getByRole('button', { name: 'Submit Grievance' }))

    await waitFor(() => {
      expect(onCreated).toHaveBeenCalledTimes(1)
    })
    // Manually repositioned map pin preserves MANUAL_MAP_PIN_CONFIRMED provenance without claiming BROWSER_GPS_CONFIRMED
    expect(submittedPayloads).toHaveLength(1)
    expect(submittedPayloads[0].location).toEqual({
      latitude: 19.153111,
      longitude: 77.319444,
      accuracy_metres: null,
      captured_at: null,
      location_source: 'MANUAL_MAP_PIN_CONFIRMED',
      consent_granted: false,
      confirmed_by_citizen: true,
    })
    expect(submittedPayloads[0].locality).toBe('Station Road, Vazirabad')
  })

  it('renders localized Hindi & Marathi address search labels cleanly', async () => {
    setupSignedInAuth()
    window.localStorage.setItem('loksuno.preauth_language', 'hi')
    render(
      <LocaleProvider isAuthenticated={false}>
        <NewGrievanceScreen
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

    const stepsNavHi = screen.getByRole('navigation').querySelectorAll('button')
    fireEvent.click(stepsNavHi[1])
    expect(screen.getByText('या पता / स्थल से स्थान खोजें')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'पता खोजें' })).toBeInTheDocument()
  })

  it('renders Marathi address search labels cleanly', async () => {
    setupSignedInAuth()
    window.localStorage.setItem('loksuno.preauth_language', 'mr')
    render(
      <LocaleProvider isAuthenticated={false}>
        <NewGrievanceScreen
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

    const stepsNavMr = screen.getByRole('navigation').querySelectorAll('button')
    fireEvent.click(stepsNavMr[1])
    expect(screen.getByText('किंवा पत्ता / ओळखीच्या ठिकाणावरून शोधा')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'पत्ता शोधा' })).toBeInTheDocument()
  })
})
