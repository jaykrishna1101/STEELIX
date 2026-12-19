import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocationMapPicker } from '../../components/LocationMapPicker'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import type { CitizenMapLayersResponse } from '../../types/citizen'

const fitBoundsSpy = vi.fn()
const setViewSpy = vi.fn()

vi.mock('react-leaflet', () => ({
  MapContainer: ({ children }: { children: React.ReactNode }) => (
    <div data-testid="leaflet-map-container">
      {children}
      <div className="leaflet-control-attribution">
        <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors
      </div>
    </div>
  ),
  TileLayer: ({ url }: { url: string }) => <div data-testid="leaflet-tile-layer" data-url={url} />,
  Circle: () => <div data-testid="leaflet-accuracy-circle" />,
  CircleMarker: ({ children }: { children?: React.ReactNode }) => (
    <div data-testid="leaflet-circle-marker">{children}</div>
  ),
  GeoJSON: ({ data, children }: { data: unknown; children?: React.ReactNode }) => (
    <div data-testid="leaflet-taluka-geojson" data-geom={JSON.stringify(data)}>
      {children}
    </div>
  ),
  Popup: ({ children }: { children?: React.ReactNode }) => (
    <div data-testid="leaflet-popup">{children}</div>
  ),
  Marker: ({ position }: { position: [number, number] }) => (
    <div data-testid="leaflet-selected-marker" data-position={`${position[0]},${position[1]}`} />
  ),
  useMap: () => ({
    getZoom: () => 12,
    getBounds: () => ({
      getNorth: () => 19.4,
      getSouth: () => 18.9,
      getEast: () => 77.7,
      getWest: () => 77.1,
    }),
    setView: setViewSpy,
    fitBounds: fitBoundsSpy,
  }),
  useMapEvents: () => ({
    getZoom: () => 12,
    getBounds: () => ({
      getNorth: () => 19.4,
      getSouth: () => 18.9,
      getEast: () => 77.7,
      getWest: () => 77.1,
    }),
  }),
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

const SAMPLE_MULTI_TALUKA_RESPONSE: CitizenMapLayersResponse = {
  layers: [
    { id: 'my_submitted_grievances', available: true, unavailable_reason: null, feature_count: 0 },
    { id: 'grievance_clusters', available: true, unavailable_reason: null, feature_count: 0 },
    { id: 'grievance_heatmap', available: true, unavailable_reason: null, feature_count: 0 },
    {
      id: 'shared_grievance_heatmap',
      available: false,
      unavailable_reason: 'CROSS_CITIZEN_AGGREGATION_NOT_AUTHORISED',
      feature_count: 0,
    },
    { id: 'taluka_boundaries', available: true, unavailable_reason: null, feature_count: 2 },
    {
      id: 'department_service_areas',
      available: false,
      unavailable_reason: 'NO_VERIFIED_SERVICE_AREA_GEOMETRY',
      feature_count: 0,
    },
  ],
  my_grievances: [],
  taluka_boundaries: [
    {
      id: 'a7a15f67-6f5c-4774-bd78-f6e626ab4113',
      code: 'TALUKA-NANDED',
      name: 'Nanded',
      geometry: {
        type: 'MultiPolygon',
        coordinates: [
          [
            [
              [77.16, 19.07],
              [77.4, 19.07],
              [77.4, 19.27],
              [77.16, 19.27],
              [77.16, 19.07],
            ],
          ],
        ],
      },
    },
    {
      id: '22d8b6b9-b2a2-439a-84fd-ad757ed728fe',
      code: 'TALUKA-ARDHAPUR',
      name: 'Ardhapur',
      geometry: {
        type: 'MultiPolygon',
        coordinates: [
          [
            [
              [77.24, 19.19],
              [77.54, 19.19],
              [77.54, 19.35],
              [77.24, 19.35],
              [77.24, 19.19],
            ],
          ],
        ],
      },
    },
  ],
  department_service_areas: [],
}

describe('LokSuno I8 Taluka Boundaries Map Layer Integration', () => {
  afterEach(() => {
    cleanup()
    window.localStorage.clear()
    setAuthClientForTests(null)
    fitBoundsSpy.mockClear()
    setViewSpy.mockClear()
    vi.restoreAllMocks()
  })

  it('toggles individual MultiPolygon taluka boundaries, renders popups & fits viewport bounds', async () => {
    mockAuthSession()
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify(SAMPLE_MULTI_TALUKA_RESPONSE), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    render(
      <LocaleProvider>
        <LocationMapPicker
          pinCoords={{ lat: 19.1383, lng: 77.321 }}
          gpsOrigin={null}
          accuracyMetres={18}
          onMovePin={vi.fn()}
        />
      </LocaleProvider>,
    )

    fireEvent.click(screen.getByRole('button', { name: /Map layers/i }))

    const talukaLayerCheckbox = await screen.findByLabelText(/Taluka boundaries/i)
    await waitFor(() => expect(talukaLayerCheckbox).not.toBeDisabled())
    expect(screen.getByText('2 taluka boundaries')).toBeInTheDocument()

    // Enable taluka boundaries layer
    fireEvent.click(talukaLayerCheckbox)
    expect(screen.getAllByTestId('leaflet-taluka-geojson')).toHaveLength(2)

    // Individual taluka toggles appear cleanly with approved names
    const ardhapurToggle = screen.getByLabelText('Ardhapur') as HTMLInputElement
    expect(ardhapurToggle.checked).toBe(true)

    // Hide Ardhapur individually -> only Nanded remains rendered
    fireEvent.click(ardhapurToggle)
    expect(screen.getAllByTestId('leaflet-taluka-geojson')).toHaveLength(1)

    // Zoom to visible boundaries triggers map.fitBounds on visible GeoJSON extents
    fireEvent.click(screen.getByRole('button', { name: /Zoom to visible boundaries/i }))
    expect(fitBoundsSpy).toHaveBeenCalledTimes(1)
    expect(fitBoundsSpy).toHaveBeenCalledWith(
      [
        [19.07, 77.16],
        [19.27, 77.4],
      ],
      { padding: [24, 24] },
    )

    // Hide all / Show all controls work cleanly and keep OSM attribution visible
    fireEvent.click(screen.getByRole('button', { name: /Hide all/i }))
    expect(screen.queryAllByTestId('leaflet-taluka-geojson')).toHaveLength(0)

    fireEvent.click(screen.getByRole('button', { name: /Show all/i }))
    expect(screen.getAllByTestId('leaflet-taluka-geojson')).toHaveLength(2)
    expect(screen.getByText('OpenStreetMap')).toBeInTheDocument()
  })

  it('keeps taluka boundaries transparently unavailable when live DB boundaries remain NULL', async () => {
    mockAuthSession()
    const emptyBoundaries: CitizenMapLayersResponse = {
      ...SAMPLE_MULTI_TALUKA_RESPONSE,
      layers: SAMPLE_MULTI_TALUKA_RESPONSE.layers.map((layer) =>
        layer.id === 'taluka_boundaries'
          ? {
              id: 'taluka_boundaries',
              available: false,
              unavailable_reason: 'NO_VERIFIED_BOUNDARY_GEOMETRY',
              feature_count: 0,
            }
          : layer,
      ),
      taluka_boundaries: [],
    }
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify(emptyBoundaries), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    render(
      <LocaleProvider>
        <LocationMapPicker
          pinCoords={{ lat: 19.1383, lng: 77.321 }}
          gpsOrigin={null}
          accuracyMetres={18}
          onMovePin={vi.fn()}
        />
      </LocaleProvider>,
    )

    fireEvent.click(screen.getByRole('button', { name: /Map layers/i }))
    const talukaCheckbox = await screen.findByLabelText(/Taluka boundaries/i)
    await waitFor(() => expect(talukaCheckbox).toBeDisabled())
    expect(screen.queryByRole('region', { name: /Individual taluka boundaries/i })).toBeNull()
    expect(screen.queryByTestId('leaflet-taluka-geojson')).toBeNull()
  })
})
