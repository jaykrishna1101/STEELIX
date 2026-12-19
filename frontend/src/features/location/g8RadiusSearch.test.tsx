import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { CitizenPortal } from '../citizen-portal/CitizenPortal'
import { MyGrievancesScreen } from '../citizen-portal/MyGrievancesScreen'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import type { CategoryMasterItem } from '../../types/citizen'
import {
  formatDistanceValue,
  formatRadiusPresetLabel,
  isValidSearchCenter,
} from './radius-search-utils'

let mapClickHandler: ((e: { latlng: { lat: number; lng: number } }) => void) | undefined

vi.mock('react-leaflet', () => ({
  MapContainer: ({ children, center }: { children: React.ReactNode; center: [number, number] }) => (
    <div data-testid="leaflet-map-container" data-center={`${center[0]},${center[1]}`}>
      {children}
      <button
        type="button"
        data-testid="simulate-map-click"
        onClick={() => mapClickHandler?.({ latlng: { lat: 19.145, lng: 77.329 } })}
      >
        MoveSearchCenter
      </button>
      <div className="leaflet-control-attribution">
        <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors
      </div>
    </div>
  ),
  TileLayer: ({ url }: { url: string }) => <div data-testid="leaflet-tile-layer" data-url={url} />,
  Circle: ({
    center,
    radius,
    children,
  }: {
    center: [number, number]
    radius: number
    children?: React.ReactNode
  }) => (
    <div data-testid="leaflet-circle" data-center={`${center[0]},${center[1]}`} data-radius={radius}>
      {children}
    </div>
  ),
  CircleMarker: ({ center, children }: { center: [number, number]; children?: React.ReactNode }) => (
    <div data-testid="leaflet-overlay-marker" data-center={`${center[0]},${center[1]}`}>
      {children}
    </div>
  ),
  GeoJSON: () => <div data-testid="leaflet-geojson" />,
  Popup: ({ children }: { children?: React.ReactNode }) => <div data-testid="leaflet-popup">{children}</div>,
  Marker: ({ position }: { position: [number, number] }) => (
    <div data-testid="leaflet-selected-marker" data-position={`${position[0]},${position[1]}`} />
  ),
  useMap: () => ({
    getZoom: () => 14,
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
    mapClickHandler = handlers.click
    return {
      getZoom: () => 14,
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
    responsible_department_name: 'Water Department',
    sla_days: 3,
    default_priority: 'HIGH',
    sensitive: false,
    identity_hiding: false,
  },
]

describe('LokSuno G8 Radius-Based Citizen Grievance Search', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    setAuthClientForTests(null)
    window.localStorage.clear()
  })

  it('validates search center coordinates and formats distance units cleanly', () => {
    expect(isValidSearchCenter({ lat: 19.1383, lng: 77.321 })).toBe(true)
    expect(isValidSearchCenter({ lat: 95, lng: 77.321 })).toBe(false)
    expect(isValidSearchCenter({ lat: Number.NaN, lng: 77.321 })).toBe(false)

    expect(formatRadiusPresetLabel(250, { metresUnit: 'm', kmUnit: 'km' })).toBe('250 m')
    expect(formatRadiusPresetLabel(1000, { metresUnit: 'm', kmUnit: 'km' })).toBe('1 km')
    expect(formatDistanceValue(142.4, { metresUnit: 'm', kmUnit: 'km' })).toBe('142 m')
    expect(formatDistanceValue(2450, { metresUnit: 'm', kmUnit: 'km' })).toBe('2.45 km')
  })

  it('supports presets, map center adjustment, GPS consent, sorted results, pagination, reset, and empty/error states', async () => {
    setAuthClientForTests({
      getSession: async () => ({
        data: {
          session: {
            access_token: 'fake-token',
            user: { id: 'u-1', email: 'citizen@example.org' },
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

    const getCurrentPositionMock = vi.fn((success: PositionCallback) => {
      success({
        coords: {
          latitude: 19.14,
          longitude: 77.325,
          accuracy: 15,
          altitude: null,
          altitudeAccuracy: null,
          heading: null,
          speed: null,
        },
        timestamp: Date.now(),
      } as GeolocationPosition)
    })
    Object.defineProperty(globalThis.navigator, 'geolocation', {
      configurable: true,
      value: { getCurrentPosition: getCurrentPositionMock },
    })

    const requestedUrls: string[] = []
    let mode: 'normal' | 'empty' | 'error' = 'normal'

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.includes('/api/v1/map/radius-search')) {
        requestedUrls.push(url)
        if (mode === 'error') {
          return new Response(JSON.stringify({ detail: 'Database busy' }), { status: 500 })
        }
        if (mode === 'empty') {
          return new Response(
            JSON.stringify({
              center_lat: 19.145,
              center_lng: 77.329,
              radius_metres: 500,
              total_count: 0,
              page: 1,
              page_size: 10,
              has_more: false,
              items: [],
            }),
            { status: 200 },
          )
        }
        const parsed = new URL(url)
        const page = Number(parsed.searchParams.get('page') ?? '1')
        const radiusMetres = Number(parsed.searchParams.get('radius_metres') ?? '1000')
        const items =
          page === 1
            ? [
                {
                  id: 'g-r1',
                  tracking_ref: 'LS-2026-RAD1',
                  title: 'Valve leakage near Station Road',
                  category_id: 'C001',
                  category_name: 'Water Supply',
                  subcategory: 'Pipe leakage',
                  canonical_status: 'SUBMITTED',
                  status_label: 'Submitted',
                  created_at: '2026-11-28T10:00:00Z',
                  distance_metres: 145.0,
                  latitude: 19.1391,
                  longitude: 77.3218,
                },
              ]
            : [
                {
                  id: 'g-r2',
                  tracking_ref: 'LS-2026-RAD2',
                  title: 'Low pressure in Shivaji Nagar',
                  category_id: 'C001',
                  category_name: 'Water Supply',
                  subcategory: 'No water',
                  canonical_status: 'IN_PROGRESS',
                  status_label: 'In Progress',
                  created_at: '2026-11-27T10:00:00Z',
                  distance_metres: 1320.0,
                  latitude: 19.148,
                  longitude: 77.331,
                },
              ]
        return new Response(
          JSON.stringify({
            center_lat: Number(parsed.searchParams.get('latitude')),
            center_lng: Number(parsed.searchParams.get('longitude')),
            radius_metres: radiusMetres,
            total_count: 11,
            page,
            page_size: 10,
            has_more: page === 1,
            items,
          }),
          { status: 200 },
        )
      }
      return new Response(JSON.stringify({ detail: 'Not mocked' }), { status: 404 })
    })

    const onOpenDetail = vi.fn()
    render(
      <LocaleProvider isAuthenticated={false}>
        <MyGrievancesScreen
          data={{
            counts: { total: 0, under_review: 0, in_progress: 0, resolved: 0, closed: 0 },
            items: [],
          }}
          categories={SAMPLE_CATEGORIES}
          activeFilter="all"
          isLoading={false}
          errorMessage={null}
          onChangeFilter={vi.fn()}
          onRetry={vi.fn()}
          onOpenDetail={onOpenDetail}
          onRaiseNew={vi.fn()}
        />
      </LocaleProvider>,
    )

    // GPS must NEVER be requested automatically
    expect(getCurrentPositionMock).not.toHaveBeenCalled()

    // Expand radius search section
    fireEvent.click(screen.getByRole('button', { name: 'Search nearby on map' }))
    expect(screen.getByRole('heading', { name: 'Radius-based grievance search' })).toBeInTheDocument()
    expect(getCurrentPositionMock).not.toHaveBeenCalled()

    // Default radius is 1 km circle overlay
    const circle = screen.getByTestId('leaflet-circle')
    expect(circle).toHaveAttribute('data-radius', '1000')

    // Adjust search center by clicking map
    fireEvent.click(screen.getByTestId('simulate-map-click'))
    expect(screen.getByTestId('leaflet-circle')).toHaveAttribute('data-center', '19.145,77.329')

    // Select 2 km preset and search
    fireEvent.click(screen.getByRole('button', { name: '2 km' }))
    expect(screen.getByTestId('leaflet-circle')).toHaveAttribute('data-radius', '2000')
    fireEvent.click(screen.getByRole('button', { name: 'Search within radius' }))

    await waitFor(() => {
      expect(screen.getByText('11 of your grievances found within 2 km.')).toBeInTheDocument()
    })
    expect(screen.getAllByText('LS-2026-RAD1')).toHaveLength(2)
    expect(screen.getAllByText('145 m away')).toHaveLength(2)

    // Pagination page 2
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => {
      expect(screen.getAllByText('LS-2026-RAD2')).toHaveLength(2)
    })
    expect(screen.getAllByText('1.32 km away')).toHaveLength(2)

    // Open grievance detail from radius result
    fireEvent.click(screen.getAllByRole('button', { name: 'Open details' })[1])
    expect(onOpenDetail).toHaveBeenCalledWith('LS-2026-RAD2')

    // Explicit GPS consent workflow centers map cleanly
    fireEvent.click(screen.getByRole('button', { name: 'Use my current location' }))
    expect(getCurrentPositionMock).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Allow & detect location' }))
    await waitFor(() => {
      expect(getCurrentPositionMock).toHaveBeenCalledTimes(1)
      expect(screen.getAllByTestId('leaflet-circle')[0]).toHaveAttribute('data-center', '19.14,77.325')
    })

    // Clear / Reset resets preset to 1 km and clears results
    fireEvent.click(screen.getByRole('button', { name: 'Clear / Reset' }))
    expect(screen.getAllByTestId('leaflet-circle')[0]).toHaveAttribute('data-radius', '1000')
    expect(screen.queryByText('LS-2026-RAD2')).not.toBeInTheDocument()

    // Empty state
    mode = 'empty'
    fireEvent.click(screen.getByRole('button', { name: '500 m' }))
    fireEvent.click(screen.getByRole('button', { name: 'Search within radius' }))
    await waitFor(() => {
      expect(screen.getByText('No matching grievances within 500 m')).toBeInTheDocument()
    })

    // Error handling
    mode = 'error'
    fireEvent.click(screen.getByRole('button', { name: 'Search within radius' }))
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Database busy')
    })
    expect(requestedUrls.some((u) => u.includes('radius_metres=2000'))).toBe(true)
    expect(requestedUrls.some((u) => u.includes('radius_metres=500'))).toBe(true)
  })

  it('renders localized Hindi & Marathi UI and opens the existing GrievanceDetailScreen route', async () => {
    setAuthClientForTests({
      getSession: async () => ({
        data: {
          session: {
            access_token: 'fake-token',
            user: { id: 'u-hi', email: 'hi@example.org' },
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

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.endsWith('/api/v1/me/profile')) {
        return new Response(
          JSON.stringify({
            id: 'u-hi',
            email: 'hi@example.org',
            display_name: 'Riya Kulkarni',
            preferred_language: 'hi',
            profile_complete: true,
            account_role: 'citizen',
          }),
          { status: 200 },
        )
      }
      if (url.includes('/api/v1/grievances?')) {
        return new Response(
          JSON.stringify({
            counts: { total: 1, under_review: 1, in_progress: 0, resolved: 0, closed: 0 },
            items: [],
          }),
          { status: 200 },
        )
      }
      if (url.endsWith('/api/v1/catalog/categories')) {
        return new Response(JSON.stringify(SAMPLE_CATEGORIES), { status: 200 })
      }
      if (url.endsWith('/api/v1/catalog/jurisdictions')) {
        return new Response('[]', { status: 200 })
      }
      if (url.includes('/api/v1/map/radius-search')) {
        return new Response(
          JSON.stringify({
            center_lat: 19.1383,
            center_lng: 77.321,
            radius_metres: 1000,
            total_count: 1,
            page: 1,
            page_size: 10,
            has_more: false,
            items: [
              {
                id: 'g-hi-1',
                tracking_ref: 'LS-2026-HI99',
                title: 'Drain cover missing',
                category_id: 'C001',
                category_name: 'Water Supply',
                subcategory: 'Pipe leakage',
                canonical_status: 'SUBMITTED',
                status_label: 'Submitted',
                created_at: '2026-11-28T10:00:00Z',
                distance_metres: 210,
                latitude: 19.139,
                longitude: 77.322,
              },
            ],
          }),
          { status: 200 },
        )
      }
      if (url.endsWith('/api/v1/grievances/LS-2026-HI99')) {
        return new Response(
          JSON.stringify({
            id: 'g-hi-1',
            tracking_ref: 'LS-2026-HI99',
            title: 'Drain cover missing',
            description: 'Missing storm drain cover near main chowk.',
            category_id: 'C001',
            category_name: 'Water Supply',
            subcategory: 'Pipe leakage',
            department_name: 'Water Department',
            taluka_name: 'Nanded',
            locality: 'Vazirabad',
            canonical_status: 'SUBMITTED',
            status_label: 'Submitted',
            priority: 'HIGH',
            is_sensitive: false,
            identity_hiding: false,
            sla_days: 3,
            sla_due_at: '2026-12-03T10:00:00Z',
            created_at: '2026-11-28T10:00:00Z',
            updated_at: '2026-11-28T10:00:00Z',
            status_history: [],
          }),
          { status: 200 },
        )
      }
      return new Response('{}', { status: 404 })
    })

    render(<CitizenPortal />)
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'मेरी शिकायतें' })).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: 'मेरी शिकायतें' }))
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'मानचित्र पर दायरे में खोजें' })).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: 'मानचित्र पर दायरे में खोजें' }))
    expect(screen.getByRole('heading', { name: 'दूरी-आधारित शिकायत खोज' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'दायरे में खोजें' }))

    await waitFor(() => {
      expect(screen.getAllByText('LS-2026-HI99')).toHaveLength(2)
    })
    fireEvent.click(screen.getAllByRole('button', { name: 'विवरण खोलें' })[1])

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'स्थिति इतिहास' })).toBeInTheDocument()
    })
    expect(screen.getByText('Drain cover missing')).toBeInTheDocument()

    // Switch portal UI to Marathi and verify Marathi radius search controls
    fireEvent.change(screen.getByLabelText('पोर्टल की भाषा चुनें'), { target: { value: 'mr' } })
    fireEvent.click(screen.getByRole('button', { name: 'माझ्या तक्रारी' }))
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'नकाशावर परिघात शोधा' })).toBeInTheDocument()
    })
  })
})
