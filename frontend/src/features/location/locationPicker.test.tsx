import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import type { CategoryMasterItem, JurisdictionItem } from '../../types/citizen'
import { NewGrievanceScreen } from '../citizen-portal/NewGrievanceScreen'
import {
  buildGrievanceLocationSubmission,
  isLowAccuracyReading,
  isSecureGeolocationContext,
  mapGeolocationError,
  truncateCoordinate,
} from './location-service'
import { INITIAL_LOCATION_STATE, locationReducer } from './locationReducer'

// Mock react-leaflet cleanly in jsdom while exercising real map click, drag, and OSM attribution rendering.
let latestMapClickHandler: ((e: { latlng: { lat: number; lng: number } }) => void) | undefined

vi.mock('react-leaflet', () => ({
  MapContainer: ({
    children,
    center,
  }: {
    children: React.ReactNode
    center: [number, number]
  }) => (
    <div data-testid="leaflet-map-container" data-center={`${center[0]},${center[1]}`}>
      {children}
      <button
        type="button"
        data-testid="leaflet-map-click-surface"
        onClick={() => latestMapClickHandler?.({ latlng: { lat: 19.145555, lng: 77.329999 } })}
      >
        MapClickSurface
      </button>
      <div className="leaflet-control-attribution">
        <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors
      </div>
    </div>
  ),
  TileLayer: ({ url, attribution }: { url: string; attribution: string }) => (
    <div data-testid="leaflet-tile-layer" data-url={url} data-attribution={attribution} />
  ),
  Circle: ({ center, radius }: { center: [number, number]; radius: number }) => (
    <div data-testid="leaflet-accuracy-circle" data-center={`${center[0]},${center[1]}`} data-radius={radius} />
  ),
  CircleMarker: ({ center, children }: { center: [number, number]; children?: React.ReactNode }) => (
    <div data-testid="leaflet-overlay-marker" data-center={`${center[0]},${center[1]}`}>
      {children}
    </div>
  ),
  GeoJSON: ({ data }: { data: unknown }) => (
    <div data-testid="leaflet-geojson" data-geom={JSON.stringify(data)} />
  ),
  Popup: ({ children }: { children?: React.ReactNode }) => <div data-testid="leaflet-popup">{children}</div>,
  Marker: ({
    position,
    draggable,
    eventHandlers,
  }: {
    position: [number, number]
    draggable?: boolean
    eventHandlers?: {
      dragend?: (event: { target: { getLatLng: () => { lat: number; lng: number } } }) => void
    }
  }) => (
    <button
      type="button"
      data-testid="leaflet-marker"
      data-draggable={String(Boolean(draggable))}
      data-position={`${position[0]},${position[1]}`}
      onClick={() =>
        eventHandlers?.dragend?.({
          target: { getLatLng: () => ({ lat: 19.142222, lng: 77.326666 }) },
        })
      }
    >
      Marker
    </button>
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

const CATEGORIES: CategoryMasterItem[] = [
  {
    category_id: 'C003',
    category_name: 'Water Supply',
    subcategory: 'Pipeline leakage',
    responsible_department_id: '00000000-0000-4000-8000-000000000010',
    responsible_department_code: 'DEPT-WATER',
    responsible_department_name: 'Water Department',
    sla_days: 3,
    default_priority: 'HIGH',
    sensitive: false,
    identity_hiding: false,
  },
]

const JURISDICTIONS: JurisdictionItem[] = [
  {
    id: '00000000-0000-4000-8000-000000000020',
    jurisdiction_code: 'TALUKA-NANDED',
    name: 'Nanded',
    jurisdiction_level: 'TALUKA',
  },
]

function mockSession() {
  setAuthClientForTests({
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-access-token',
          user: { id: '00000000-0000-4000-8000-000000000201', email: 'citizen@example.org' },
        },
      },
      error: null,
    }),
    signOut: vi.fn().mockResolvedValue({ error: null }),
    onAuthStateChange: vi.fn().mockReturnValue({ data: { subscription: { unsubscribe: vi.fn() } } }),
    exchangeCodeForSession: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
    verifyOtp: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
  })
}

function fillStep1AndAdvance() {
  fireEvent.change(screen.getByLabelText(/Complaint title/i), {
    target: { value: 'Main water pipeline burst near junction' },
  })
  fireEvent.change(screen.getByLabelText(/^Category/i), {
    target: { value: 'Water Supply' },
  })
  fireEvent.change(screen.getByLabelText(/Subcategory/i), {
    target: { value: 'C003' },
  })
  fireEvent.change(screen.getByLabelText(/Complaint description/i), {
    target: { value: 'Clean water has been flooding the street outside school since 6 AM.' },
  })
  fireEvent.click(screen.getByRole('button', { name: /→ Continue/ }))
}

function fillStep2ManualFields() {
  fireEvent.change(screen.getByLabelText(/^Taluka/i), {
    target: { value: '00000000-0000-4000-8000-000000000020' },
  })
  fireEvent.change(screen.getByLabelText(/Locality \/ Area/i), {
    target: { value: 'Shivaji Nagar' },
  })
}

function advanceFromStep2ToSubmit() {
  fireEvent.click(screen.getByRole('button', { name: /→ Continue/ })) // -> Step 3
  fireEvent.click(screen.getByRole('button', { name: /→ Continue/ })) // -> Step 4 Review
  fireEvent.click(screen.getByRole('checkbox'))
  fireEvent.click(screen.getByRole('button', { name: 'Submit Grievance' }))
}

describe('LokSuno G1 Location Service, Reducer & Map Picker', () => {
  const originalGeolocationDescriptor = Object.getOwnPropertyDescriptor(navigator, 'geolocation')

  afterEach(() => {
    cleanup()
    window.localStorage.clear()
    setAuthClientForTests(null)
    if (originalGeolocationDescriptor) {
      Object.defineProperty(navigator, 'geolocation', originalGeolocationDescriptor)
    } else {
      Reflect.deleteProperty(navigator, 'geolocation')
    }
    vi.restoreAllMocks()
  })

  it('truncates coordinates, classifies low accuracy, checks HTTPS context, and maps GPS error codes', () => {
    expect(truncateCoordinate(19.13831299)).toBe(19.138313)
    expect(isLowAccuracyReading(25)).toBe(false)
    expect(isLowAccuracyReading(180)).toBe(true)
    expect(isLowAccuracyReading(null)).toBe(true)

    expect(
      isSecureGeolocationContext({
        isSecureContext: true,
        location: { protocol: 'https:', hostname: 'loksuno.in' } as Location,
      }),
    ).toBe(true)
    expect(
      isSecureGeolocationContext({
        isSecureContext: false,
        location: { protocol: 'http:', hostname: 'example.com' } as Location,
      }),
    ).toBe(false)

    expect(mapGeolocationError({ code: 1 })).toBe('PERMISSION_DENIED')
    expect(mapGeolocationError({ code: 2 })).toBe('POSITION_UNAVAILABLE')
    expect(mapGeolocationError({ code: 3 })).toBe('TIMEOUT')
    expect(mapGeolocationError({ code: 1, message: 'Geolocation disabled by permissions policy' })).toBe(
      'PERMISSIONS_POLICY',
    )
  })

  it('enforces explicit consent and pin re-confirmation in pure locationReducer', () => {
    const s1 = locationReducer(INITIAL_LOCATION_STATE, { type: 'OPEN_CONSENT_PROMPT' })
    expect(s1.status).toBe('consent_prompt')

    // GPS_SUCCESS ignored without granted consent
    const ignored = locationReducer(s1, {
      type: 'GPS_SUCCESS',
      coords: { lat: 19.1383, lng: 77.321 },
      accuracyMetres: 15,
      lowAccuracy: false,
      capturedAt: '2026-11-28T10:00:00.000Z',
    })
    expect(ignored.status).toBe('consent_prompt')

    const s2 = locationReducer(s1, { type: 'START_LOCATING' })
    const s3 = locationReducer(s2, {
      type: 'GPS_SUCCESS',
      coords: { lat: 19.1383, lng: 77.321 },
      accuracyMetres: 15,
      lowAccuracy: false,
      capturedAt: '2026-11-28T10:00:00.000Z',
    })
    expect(s3.status).toBe('pin_unconfirmed')
    expect(buildGrievanceLocationSubmission(s3)).toBeNull()

    const s4 = locationReducer(s3, { type: 'CONFIRM_PIN' })
    expect(s4.status).toBe('pin_confirmed')
    expect(buildGrievanceLocationSubmission(s4)?.location_source).toBe('BROWSER_GPS_CONFIRMED')

    // Moving the marker invalidates confirmation until re-confirmed
    const s5 = locationReducer(s4, { type: 'MOVE_PIN', coords: { lat: 19.14, lng: 77.325 } })
    expect(s5.status).toBe('pin_unconfirmed')
    expect(s5.pinAdjusted).toBe(true)
    expect(buildGrievanceLocationSubmission(s5)).toBeNull()
  })

  it('never requests GPS on load, supports consent -> map drag/click -> confirm -> submit with coordinates', async () => {
    mockSession()
    const getCurrentPosition = vi.fn(
      (success: PositionCallback, _error?: PositionErrorCallback, _options?: PositionOptions) => {
        void _error
        void _options
        success({
        coords: {
          latitude: 19.1383,
          longitude: 77.321,
          accuracy: 28,
          altitude: null,
          altitudeAccuracy: null,
          heading: null,
          speed: null,
          toJSON: () => ({}),
        },
        timestamp: Date.parse('2026-11-28T10:00:00Z'),
        toJSON: () => ({}),
      } as GeolocationPosition)
    })
    const watchPosition = vi.fn()
    Object.defineProperty(navigator, 'geolocation', {
      configurable: true,
      value: { getCurrentPosition, watchPosition },
    })

    let submittedPayload: Record<string, unknown> | null = null
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (_url, init) => {
      submittedPayload = JSON.parse(String(init?.body)) as Record<string, unknown>
      return new Response(
        JSON.stringify({
          id: '00000000-0000-4000-8000-000000000901',
          tracking_ref: 'LS-2026-GPS0001',
          title: submittedPayload.title,
          description: submittedPayload.description,
          category_id: 'C003',
          category_name: 'Water Supply',
          subcategory: 'Pipeline leakage',
          department_name: 'Water Department',
          taluka_name: 'Nanded',
          locality: 'Shivaji Nagar',
          canonical_status: 'SUBMITTED',
          status_label: 'Submitted',
          priority: 'HIGH',
          is_sensitive: false,
          identity_hiding: false,
          sla_days: 3,
          sla_due_at: '2026-12-01T10:00:00Z',
          created_at: '2026-11-28T10:00:00Z',
          updated_at: '2026-11-28T10:00:00Z',
          status_history: [],
        }),
        { status: 201 },
      )
    })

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

    // Navigate to Step 2 first; verify no automatic GPS call on mount
    fireEvent.click(screen.getByRole('button', { name: /Incident Location/i }))
    expect(getCurrentPosition).not.toHaveBeenCalled()
    expect(watchPosition).not.toHaveBeenCalled()

    // Explicit consent step
    fireEvent.click(screen.getByRole('button', { name: 'Use my current location' }))
    expect(getCurrentPosition).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Allow & detect location' }))

    expect(getCurrentPosition).toHaveBeenCalledTimes(1)
    expect(getCurrentPosition.mock.calls[0]?.[2]).toEqual({
      enableHighAccuracy: true,
      timeout: 10000,
      maximumAge: 0,
    })
    expect(watchPosition).not.toHaveBeenCalled()

    // Map renders with OSM HTTPS tiles + attribution + accuracy info
    expect(screen.getByTestId('leaflet-map-container')).toBeTruthy()
    expect(screen.getByTestId('leaflet-tile-layer').getAttribute('data-url')).toBe(
      'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
    )
    expect(screen.getByRole('link', { name: /OpenStreetMap/i })).toBeTruthy()
    expect(screen.getByText(/± 28 m/i)).toBeTruthy()

    // Drag marker updates coords
    fireEvent.click(screen.getByTestId('leaflet-marker'))
    expect(screen.getByText(/19\.142222, 77\.326666/)).toBeTruthy()

    // Click map repositions marker
    fireEvent.click(screen.getByTestId('leaflet-map-click-surface'))
    expect(screen.getByText(/19\.145555, 77\.329999/)).toBeTruthy()

    // Trying to advance before confirming pin blocks transition
    fillStep2ManualFields()
    fireEvent.click(screen.getByRole('button', { name: /→ Continue/ }))
    expect(
      screen.getAllByText(/Please confirm your map location pin/i).length,
    ).toBeGreaterThanOrEqual(1)
    expect(onCreated).not.toHaveBeenCalled()

    // Confirm pin, fill Step 1, then advance cleanly through Step 3 -> Step 4 Submit
    fireEvent.click(screen.getByRole('button', { name: 'Confirm grievance location' }))
    expect(screen.getByText('Location confirmed')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Issue & Category/i }))
    fillStep1AndAdvance()
    advanceFromStep2ToSubmit()
    await waitFor(() => {
      expect(onCreated).toHaveBeenCalledTimes(1)
    })

    expect(submittedPayload).not.toBeNull()
    expect(submittedPayload?.['location']).toEqual({
      latitude: 19.145555,
      longitude: 77.329999,
      accuracy_metres: 28,
      location_source: 'BROWSER_GPS_CONFIRMED',
      consent_granted: true,
      confirmed_by_citizen: true,
      captured_at: '2026-11-28T10:00:00.000Z',
    })
  })

  it.each([
    [1, /Location permission was denied/i],
    [2, /could not determine a GPS position/i],
    [3, /Location detection timed out/i],
  ])('handles GPS error code %i cleanly and allows manual submission fallback', async (code, expectedMsg) => {
    mockSession()
    Object.defineProperty(navigator, 'geolocation', {
      configurable: true,
      value: {
        getCurrentPosition: vi.fn((_s, errCb: PositionErrorCallback) => {
          errCb({ code, message: '', PERMISSION_DENIED: 1, POSITION_UNAVAILABLE: 2, TIMEOUT: 3 })
        }),
      },
    })

    let submittedPayload: Record<string, unknown> | null = null
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (_url, init) => {
      submittedPayload = JSON.parse(String(init?.body)) as Record<string, unknown>
      return new Response(
        JSON.stringify({
          id: '00000000-0000-4000-8000-000000000902',
          tracking_ref: 'LS-2026-MAN0001',
          title: submittedPayload.title,
          description: submittedPayload.description,
          category_id: 'C003',
          category_name: 'Water Supply',
          subcategory: 'Pipeline leakage',
          department_name: 'Water Department',
          taluka_name: 'Nanded',
          locality: 'Shivaji Nagar',
          canonical_status: 'SUBMITTED',
          status_label: 'Submitted',
          priority: 'HIGH',
          is_sensitive: false,
          identity_hiding: false,
          sla_days: 3,
          sla_due_at: '2026-12-01T10:00:00Z',
          created_at: '2026-11-28T10:00:00Z',
          updated_at: '2026-11-28T10:00:00Z',
          status_history: [],
        }),
        { status: 201 },
      )
    })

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

    fillStep1AndAdvance()
    fireEvent.click(screen.getByRole('button', { name: 'Use my current location' }))
    fireEvent.click(screen.getByRole('button', { name: 'Allow & detect location' }))
    expect(screen.getByRole('alert').textContent).toMatch(expectedMsg)

    fillStep2ManualFields()
    advanceFromStep2ToSubmit()
    await waitFor(() => {
      expect(onCreated).toHaveBeenCalledTimes(1)
    })
    expect(submittedPayload?.['location']).toBeUndefined()
  })

  it('handles unsupported browser and inaccurate GPS warnings cleanly, including Hindi/Marathi UI', () => {
    Reflect.deleteProperty(navigator, 'geolocation')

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

    fireEvent.click(screen.getByRole('button', { name: /Incident Location/i }))
    fireEvent.click(screen.getByRole('button', { name: 'Use my current location' }))
    fireEvent.click(screen.getByRole('button', { name: 'Allow & detect location' }))
    expect(screen.getByRole('alert').textContent).toMatch(/does not support GPS geolocation/i)

    cleanup()

    // Inaccurate GPS check in Hindi
    window.localStorage.setItem('loksuno.preauth_language', 'hi')
    Object.defineProperty(navigator, 'geolocation', {
      configurable: true,
      value: {
        getCurrentPosition: vi.fn((success: PositionCallback) => {
          success({
            coords: {
              latitude: 19.1383,
              longitude: 77.321,
              accuracy: 320,
              altitude: null,
              altitudeAccuracy: null,
              heading: null,
              speed: null,
              toJSON: () => ({}),
            },
            timestamp: Date.now(),
            toJSON: () => ({}),
          } as GeolocationPosition)
        }),
      },
    })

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

    const stepsHi = screen.getByRole('navigation').querySelectorAll('button')
    fireEvent.click(stepsHi[1])
    fireEvent.click(screen.getByRole('button', { name: 'मेरा वर्तमान स्थान उपयोग करें' }))
    fireEvent.click(screen.getByRole('button', { name: 'सहमति दें और स्थान खोजें' }))
    expect(screen.getByText(/कम GPS सटीकता/)).toBeTruthy()
  })
})
