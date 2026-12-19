import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocationMapPicker } from '../../components/LocationMapPicker'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import {
  applyServerLayerAvailability,
  createInitialMapLayers,
  resetMapLayersToDefault,
  toggleMapLayerVisibility,
} from './map-layers'

let latestMapClickHandler: ((e: { latlng: { lat: number; lng: number } }) => void) | undefined
const setViewSpy = vi.fn()

vi.mock('react-leaflet', () => ({
  MapContainer: ({ children, center }: { children: React.ReactNode; center: [number, number] }) => (
    <div data-testid="leaflet-map-container" data-center={`${center[0]},${center[1]}`}>
      {children}
      <button
        type="button"
        data-testid="leaflet-map-click-surface"
        onClick={() => latestMapClickHandler?.({ latlng: { lat: 19.145555, lng: 77.329999 } })}
      >
        ClickMap
      </button>
      <div className="leaflet-control-attribution">
        <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors
      </div>
    </div>
  ),
  TileLayer: ({ url }: { url: string }) => <div data-testid="leaflet-tile-layer" data-url={url} />,
  Circle: ({ center, radius }: { center: [number, number]; radius: number }) => (
    <div data-testid="leaflet-accuracy-circle" data-center={`${center[0]},${center[1]}`} data-radius={radius} />
  ),
  CircleMarker: ({ center, children }: { center: [number, number]; children?: React.ReactNode }) => (
    <div data-testid="leaflet-my-grievance-marker" data-center={`${center[0]},${center[1]}`}>
      {children}
    </div>
  ),
  GeoJSON: ({ data }: { data: unknown }) => (
    <div data-testid="leaflet-geojson-layer" data-geom={JSON.stringify(data)} />
  ),
  Popup: ({ children }: { children?: React.ReactNode }) => <div data-testid="leaflet-popup">{children}</div>,
  Marker: ({ position }: { position: [number, number] }) => (
    <div data-testid="leaflet-selected-marker" data-position={`${position[0]},${position[1]}`} />
  ),
  useMap: () => ({
    getZoom: () => 16,
    getBounds: () => ({
      getNorth: () => 19.3,
      getSouth: () => 19.0,
      getEast: () => 77.5,
      getWest: () => 77.1,
    }),
    setView: setViewSpy,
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

function mockAuthSession() {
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

describe('LokSuno G5 Multiple Map Layers', () => {
  afterEach(() => {
    cleanup()
    window.localStorage.clear()
    setAuthClientForTests(null)
    setViewSpy.mockClear()
    vi.restoreAllMocks()
  })

  it('prevents toggling unavailable boundary layers and resets defaults cleanly', () => {
    const initial = createInitialMapLayers()
    const unavailableAfterToggle = toggleMapLayerVisibility(initial, 'taluka_boundaries')
    expect(unavailableAfterToggle.find((l) => l.id === 'taluka_boundaries')?.visible).toBe(false)

    const toggledMyGrievances = toggleMapLayerVisibility(initial, 'my_submitted_grievances')
    expect(toggledMyGrievances.find((l) => l.id === 'my_submitted_grievances')?.visible).toBe(true)

    const reconciled = applyServerLayerAvailability(toggledMyGrievances, {
      layers: [
        { id: 'my_submitted_grievances', available: true, unavailable_reason: null, feature_count: 2 },
        {
          id: 'taluka_boundaries',
          available: false,
          unavailable_reason: 'NO_VERIFIED_BOUNDARY_GEOMETRY',
          feature_count: 0,
        },
        {
          id: 'department_service_areas',
          available: false,
          unavailable_reason: 'NO_VERIFIED_SERVICE_AREA_GEOMETRY',
          feature_count: 0,
        },
      ],
      my_grievances: [],
      taluka_boundaries: [],
      department_service_areas: [],
    })
    expect(reconciled.find((l) => l.id === 'my_submitted_grievances')?.featureCount).toBe(2)
    expect(reconciled.find((l) => l.id === 'taluka_boundaries')?.available).toBe(false)

    const reset = resetMapLayersToDefault(reconciled)
    expect(reset.find((l) => l.id === 'my_submitted_grievances')?.visible).toBe(false)
    expect(reset.find((l) => l.id === 'current_grievance_pin')?.visible).toBe(true)
  })

  it('toggles layers, renders citizen non-sensitive grievance pins, keeps selected pin intact, and marks NULL boundaries unavailable', async () => {
    mockAuthSession()
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          layers: [
            {
              id: 'my_submitted_grievances',
              available: true,
              unavailable_reason: null,
              feature_count: 1,
            },
            {
              id: 'taluka_boundaries',
              available: false,
              unavailable_reason: 'NO_VERIFIED_BOUNDARY_GEOMETRY',
              feature_count: 0,
            },
            {
              id: 'department_service_areas',
              available: false,
              unavailable_reason: 'NO_VERIFIED_SERVICE_AREA_GEOMETRY',
              feature_count: 0,
            },
          ],
          my_grievances: [
            {
              id: '00000000-0000-4000-8000-000000000701',
              tracking_ref: 'LS-2026-PREV01',
              title: 'Streetlight dark at main lane',
              category_id: 'C001',
              category_name: 'Streetlight',
              canonical_status: 'SUBMITTED',
              status_label: 'Submitted',
              latitude: 19.14,
              longitude: 77.322,
              accuracy_metres: 19,
              created_at: '2026-11-28T10:00:00Z',
            },
          ],
          taluka_boundaries: [],
          department_service_areas: [],
        }),
        { status: 200 },
      ),
    )

    const onMovePin = vi.fn()
    render(
      <LocaleProvider>
        <LocationMapPicker
          pinCoords={{ lat: 19.145555, lng: 77.329999 }}
          gpsOrigin={{ lat: 19.1383, lng: 77.321 }}
          accuracyMetres={24}
          onMovePin={onMovePin}
        />
      </LocaleProvider>,
    )

    // Base map and selected marker present
    expect(screen.getByTestId('leaflet-tile-layer').getAttribute('data-url')).toBe(
      'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
    )
    expect(screen.getByTestId('leaflet-selected-marker').getAttribute('data-position')).toBe(
      '19.145555,77.329999',
    )
    expect(screen.queryByTestId('leaflet-my-grievance-marker')).toBeNull()

    // Open layers control
    const toggleBtn = screen.getByRole('button', { name: /Map layers/i })
    expect(toggleBtn.getAttribute('aria-expanded')).toBe('false')
    fireEvent.click(toggleBtn)
    expect(toggleBtn.getAttribute('aria-expanded')).toBe('true')

    await waitFor(() => {
      expect(screen.getByText('1 saved pins')).toBeTruthy()
    })

    // Unavailable boundary layers remain disabled and never render fake polygons
    const talukaCheckbox = screen.getByLabelText(/Taluka boundaries/i) as HTMLInputElement
    const deptCheckbox = screen.getByLabelText(/Department service areas/i) as HTMLInputElement
    expect(talukaCheckbox.disabled).toBe(true)
    expect(deptCheckbox.disabled).toBe(true)
    expect(screen.queryByTestId('leaflet-geojson-layer')).toBeNull()

    // Toggle My submitted grievances ON -> marker appears cleanly while selected pin stays intact
    const myGrievancesCheckbox = screen.getByLabelText(/My submitted grievances/i) as HTMLInputElement
    expect(myGrievancesCheckbox.disabled).toBe(false)
    fireEvent.click(myGrievancesCheckbox)

    expect(screen.getByTestId('leaflet-my-grievance-marker').getAttribute('data-center')).toBe(
      '19.14,77.322',
    )
    expect(screen.getByText('LS-2026-PREV01')).toBeTruthy()
    expect(screen.getByTestId('leaflet-selected-marker').getAttribute('data-position')).toBe(
      '19.145555,77.329999',
    )
    expect(onMovePin).not.toHaveBeenCalled()

    // Reset map view restores default overlays AND keeps adjusted selected marker intact
    fireEvent.click(screen.getByRole('button', { name: 'Reset map view' }))
    expect(screen.queryByTestId('leaflet-my-grievance-marker')).toBeNull()
    expect(screen.getByTestId('leaflet-selected-marker').getAttribute('data-position')).toBe(
      '19.145555,77.329999',
    )
    expect(setViewSpy).toHaveBeenCalledWith([19.145555, 77.329999], 16)

    // Escape closes the open layer control panel cleanly
    const panelRegion = screen.getByRole('region', { name: 'Configure geographic map layers' })
    fireEvent.keyDown(panelRegion, { key: 'Escape' })
    expect(toggleBtn.getAttribute('aria-expanded')).toBe('false')
  })

  it.each([
    ['hi', /मानचित्र परतें/i, /मानचित्र दृश्य रीसेट करें/i],
    ['mr', /नकाशा स्तर/i, /नकाशा दृश्य रीसेट करा/i],
  ])('renders translated map layer controls for %s locale', (lang, togglePattern, resetPattern) => {
    window.localStorage.setItem('loksuno.preauth_language', lang)
    render(
      <LocaleProvider>
        <LocationMapPicker
          pinCoords={{ lat: 19.1383, lng: 77.321 }}
          gpsOrigin={{ lat: 19.1383, lng: 77.321 }}
          accuracyMetres={20}
          onMovePin={vi.fn()}
        />
      </LocaleProvider>,
    )
    expect(screen.getByRole('button', { name: togglePattern })).toBeTruthy()
    expect(screen.getByRole('button', { name: resetPattern })).toBeTruthy()
  })
})
