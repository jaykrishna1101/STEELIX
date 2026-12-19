import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { CitizenPortal } from '../citizen-portal/CitizenPortal'
import { MyGrievancesScreen } from '../citizen-portal/MyGrievancesScreen'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import type { CategoryMasterItem } from '../../types/citizen'
import { validatePolygonGeoJson } from './area-selection-utils'

type ListenerMap = Record<string, ((event: unknown) => void)[]>
const mapListeners: ListenerMap = {}
const layerListenersMap = new WeakMap<object, ListenerMap>()

const enableDrawMock = vi.fn()
const disableDrawMock = vi.fn()
const disableGlobalEditModeMock = vi.fn()
const setGlobalOptionsMock = vi.fn()
const removeLayerMock = vi.fn()
const layerPmEnableMock = vi.fn()
const layerPmDisableMock = vi.fn()

function emitMapEvent(type: string, event: unknown) {
  for (const fn of mapListeners[type] ?? []) {
    fn(event)
  }
}

function createFakeDrawnLayer(coords: [number, number][][]) {
  const listeners: ListenerMap = {}
  let currentCoords = coords
  const layerObj = {
    on(type: string, fn: (e: unknown) => void) {
      listeners[type] = listeners[type] ?? []
      listeners[type].push(fn)
      return this
    },
    emitEdit(nextCoords: [number, number][][]) {
      currentCoords = nextCoords
      for (const fn of listeners['pm:edit'] ?? []) {
        fn({ layer: this })
      }
    },
    setStyle: vi.fn(),
    toGeoJSON: () => ({
      type: 'Feature',
      geometry: { type: 'Polygon', coordinates: currentCoords },
    }),
    pm: {
      enable: layerPmEnableMock,
      disable: layerPmDisableMock,
    },
  }
  layerListenersMap.set(layerObj, listeners)
  return layerObj
}

let activeLayerList: ReturnType<typeof createFakeDrawnLayer>[] = []

const stableMockMap = {
  getZoom: () => 14,
  getBounds: () => ({
    getNorth: () => 19.3,
    getSouth: () => 19.0,
    getEast: () => 77.5,
    getWest: () => 77.1,
  }),
  setView: vi.fn(),
  fitBounds: vi.fn(),
  on(type: string, fn: (e: unknown) => void) {
    mapListeners[type] = mapListeners[type] ?? []
    mapListeners[type].push(fn)
  },
  off(type: string, fn: (e: unknown) => void) {
    mapListeners[type] = (mapListeners[type] ?? []).filter((item) => item !== fn)
  },
  hasLayer: (layer: ReturnType<typeof createFakeDrawnLayer>) => activeLayerList.includes(layer),
  addLayer: vi.fn(),
  removeLayer: (layer: ReturnType<typeof createFakeDrawnLayer>) => {
    removeLayerMock(layer)
    activeLayerList = activeLayerList.filter((item) => item !== layer)
  },
  pm: {
    enableDraw: enableDrawMock,
    disableDraw: disableDrawMock,
    disableGlobalEditMode: disableGlobalEditModeMock,
    setGlobalOptions: setGlobalOptionsMock,
  },
}

vi.mock('@geoman-io/leaflet-geoman-free', () => ({}))

vi.mock('react-leaflet', () => ({
  MapContainer: ({ children }: { children: React.ReactNode }) => (
    <div data-testid="leaflet-map-container">
      {children}
      <button
        type="button"
        data-testid="sim-create-polygon"
        onClick={() => {
          const layer = createFakeDrawnLayer([
            [
              [77.315, 19.132],
              [77.326, 19.132],
              [77.328, 19.142],
              [77.316, 19.144],
              [77.315, 19.132],
            ],
          ])
          activeLayerList.push(layer)
          emitMapEvent('pm:create', { shape: 'Polygon', layer })
        }}
      >
        SimPolygon
      </button>
      <button
        type="button"
        data-testid="sim-create-rectangle"
        onClick={() => {
          const layer = createFakeDrawnLayer([
            [
              [77.312, 19.13],
              [77.325, 19.13],
              [77.325, 19.14],
              [77.312, 19.14],
              [77.312, 19.13],
            ],
          ])
          activeLayerList.push(layer)
          emitMapEvent('pm:create', { shape: 'Rectangle', layer })
        }}
      >
        SimRectangle
      </button>
      <button
        type="button"
        data-testid="sim-edit-shape"
        onClick={() => {
          const latest = activeLayerList[activeLayerList.length - 1]
          latest?.emitEdit([
            [
              [77.312, 19.13],
              [77.33, 19.13],
              [77.33, 19.145],
              [77.312, 19.145],
              [77.312, 19.13],
            ],
          ])
        }}
      >
        SimEdit
      </button>
      <button
        type="button"
        data-testid="sim-self-intersect"
        onClick={() => {
          const bowtieLayer = createFakeDrawnLayer([
            [
              [77.31, 19.13],
              [77.33, 19.15],
              [77.33, 19.13],
              [77.31, 19.15],
              [77.31, 19.13],
            ],
          ])
          activeLayerList.push(bowtieLayer)
          emitMapEvent('pm:create', { shape: 'Polygon', layer: bowtieLayer })
        }}
      >
        SimSelfIntersect
      </button>
    </div>
  ),
  TileLayer: () => <div data-testid="leaflet-tile-layer" />,
  Circle: () => <div data-testid="leaflet-circle" />,
  CircleMarker: ({ children }: { children?: React.ReactNode }) => (
    <div data-testid="leaflet-overlay-marker">{children}</div>
  ),
  GeoJSON: () => <div data-testid="leaflet-geojson" />,
  Popup: ({ children }: { children?: React.ReactNode }) => <div data-testid="leaflet-popup">{children}</div>,
  Marker: () => <div data-testid="leaflet-selected-marker" />,
  useMap: () => stableMockMap,
  useMapEvents: () => ({
    getZoom: () => 14,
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
    category_name: 'Streetlight',
    subcategory: 'Pole outage',
    responsible_department_id: 'dept-5',
    responsible_department_code: 'D005',
    responsible_department_name: 'Electrical Department',
    sla_days: 4,
    default_priority: 'MEDIUM',
    sensitive: false,
    identity_hiding: false,
  },
]

describe('LokSuno G7 Geographical Area Drawing & Selection', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    setAuthClientForTests(null)
    window.localStorage.clear()
    activeLayerList = []
    Object.keys(mapListeners).forEach((k) => delete mapListeners[k])
    enableDrawMock.mockClear()
    disableDrawMock.mockClear()
    disableGlobalEditModeMock.mockClear()
    setGlobalOptionsMock.mockClear()
    removeLayerMock.mockClear()
    layerPmEnableMock.mockClear()
    layerPmDisableMock.mockClear()
  })

  it('validates polygon closure, self-intersection, vertex ceiling, and oversized bounds cleanly', () => {
    const valid = validatePolygonGeoJson({
      type: 'Polygon',
      coordinates: [
        [
          [77.315, 19.132],
          [77.328, 19.132],
          [77.328, 19.145],
          [77.315, 19.145],
          [77.315, 19.132],
        ],
      ],
    })
    expect(valid.valid).toBe(true)
    if (valid.valid) {
      expect(valid.vertexCount).toBe(4)
      expect(valid.areaSqKm).toBeGreaterThan(1)
    }

    const bowtie = validatePolygonGeoJson({
      type: 'Polygon',
      coordinates: [
        [
          [77.31, 19.13],
          [77.33, 19.15],
          [77.33, 19.13],
          [77.31, 19.15],
          [77.31, 19.13],
        ],
      ],
    })
    expect(bowtie).toEqual({ valid: false, reason: 'SELF_INTERSECTING' })

    const incomplete = validatePolygonGeoJson({
      type: 'Polygon',
      coordinates: [[[77.31, 19.13], [77.32, 19.14], [77.31, 19.13]]],
    })
    expect(incomplete).toEqual({ valid: false, reason: 'INCOMPLETE_POLYGON' })

    const huge = validatePolygonGeoJson(
      {
        type: 'Polygon',
        coordinates: [
          [
            [77.0, 19.0],
            [78.0, 19.0],
            [78.0, 20.0],
            [77.0, 20.0],
            [77.0, 19.0],
          ],
        ],
      },
      { maxAreaSqKm: 50 },
    )
    expect(huge).toEqual({ valid: false, reason: 'AREA_TOO_LARGE' })
  })

  it('draws polygons & rectangles, edits vertices, rejects self-intersections, searches via GeoJSON, and opens details', async () => {
    setAuthClientForTests({
      getSession: async () => ({
        data: { session: { access_token: 'fake-token', user: { id: 'u-1', email: 'c@example.org' } } },
        error: null,
      }),
      onAuthStateChange: () => ({ data: { subscription: { unsubscribe: vi.fn() } } }),
      signInWithOtp: vi.fn(),
      signOut: vi.fn(),
      verifyOtp: vi.fn(),
      exchangeCodeForSession: vi.fn(),
    } as never)

    const postedPayloads: unknown[] = []
    let emptyMode = false

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.endsWith('/api/v1/map/area-search') && init?.method === 'POST') {
        const body = JSON.parse(String(init.body))
        postedPayloads.push(body)
        if (emptyMode) {
          return new Response(
            JSON.stringify({
              shape_kind: body.shape_kind,
              vertex_count: 4,
              area_sq_km: 1.5,
              total_count: 0,
              page: 1,
              page_size: 10,
              has_more: false,
              items: [],
            }),
            { status: 200 },
          )
        }
        const page = Number(body.page ?? 1)
        const items =
          page === 1
            ? [
                {
                  id: 'g-a1',
                  tracking_ref: 'LS-2026-AR71',
                  title: 'Transformer sparking near ITM',
                  category_id: 'C003',
                  category_name: 'Streetlight',
                  subcategory: 'Pole outage',
                  canonical_status: 'SUBMITTED',
                  status_label: 'Submitted',
                  created_at: '2026-11-28T11:00:00Z',
                  latitude: 19.138,
                  longitude: 77.321,
                },
              ]
            : [
                {
                  id: 'g-a2',
                  tracking_ref: 'LS-2026-AR72',
                  title: 'Dark junction near Shivaji Statue',
                  category_id: 'C003',
                  category_name: 'Streetlight',
                  subcategory: 'Pole outage',
                  canonical_status: 'IN_PROGRESS',
                  status_label: 'In Progress',
                  created_at: '2026-11-27T11:00:00Z',
                  latitude: 19.136,
                  longitude: 77.32,
                },
              ]
        return new Response(
          JSON.stringify({
            shape_kind: body.shape_kind,
            vertex_count: 4,
            area_sq_km: 2.31,
            total_count: 11,
            page,
            page_size: 10,
            has_more: page === 1,
            items,
          }),
          { status: 200 },
        )
      }
      return new Response('{}', { status: 404 })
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

    fireEvent.click(screen.getByRole('button', { name: 'Search nearby on map' }))
    fireEvent.click(screen.getByRole('button', { name: 'Draw area (Polygon / Rectangle)' }))
    expect(screen.getByRole('heading', { name: 'Draw area grievance search' })).toBeInTheDocument()

    // Draw Polygon mode
    fireEvent.click(screen.getByRole('button', { name: 'Draw polygon' }))
    expect(enableDrawMock).toHaveBeenCalledWith(
      'Polygon',
      expect.objectContaining({ allowSelfIntersection: false }),
    )
    fireEvent.click(screen.getByTestId('sim-create-polygon'))
    expect(screen.getByText(/Temporary polygon: 4 vertices/i)).toBeInTheDocument()

    // Replace with Rectangle (must remove previous shape cleanly -> 1 active shape only)
    fireEvent.click(screen.getByRole('button', { name: 'Draw rectangle' }))
    expect(enableDrawMock).toHaveBeenCalledWith(
      'Rectangle',
      expect.objectContaining({ allowSelfIntersection: false }),
    )
    fireEvent.click(screen.getByTestId('sim-create-rectangle'))
    expect(removeLayerMock).toHaveBeenCalledTimes(1)
    expect(screen.getByText(/Temporary rectangle: 4 vertices/i)).toBeInTheDocument()

    // Edit selection vertices live
    fireEvent.click(screen.getByRole('button', { name: 'Edit selection' }))
    expect(layerPmEnableMock).toHaveBeenCalledWith({ allowSelfIntersection: false })
    fireEvent.click(screen.getByTestId('sim-edit-shape'))
    fireEvent.click(screen.getByRole('button', { name: 'Finish editing' }))

    // Search this area
    fireEvent.click(screen.getByRole('button', { name: 'Search this area' }))
    await waitFor(() => {
      expect(screen.getByText('11 of your grievances found in the selected area.')).toBeInTheDocument()
    })
    expect(screen.getAllByText('LS-2026-AR71')).toHaveLength(2)

    // Pagination Next -> open details
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => {
      expect(screen.getAllByText('LS-2026-AR72')).toHaveLength(2)
    })
    fireEvent.click(screen.getAllByRole('button', { name: 'Open details' })[1])
    expect(onOpenDetail).toHaveBeenCalledWith('LS-2026-AR72')

    // Reject self-intersecting bowtie shape cleanly
    fireEvent.click(screen.getByTestId('sim-self-intersect'))
    expect(screen.getByRole('alert')).toHaveTextContent('Polygon edges cannot cross each other.')

    // Clear selection removes active layer & results
    fireEvent.click(screen.getByRole('button', { name: 'Clear selection' }))
    expect(screen.queryByText('LS-2026-AR72')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Search this area' })).toBeDisabled()

    // Empty area result check
    emptyMode = true
    fireEvent.click(screen.getByTestId('sim-create-polygon'))
    fireEvent.click(screen.getByRole('button', { name: 'Search this area' }))
    await waitFor(() => {
      expect(screen.getByText('No matching grievances in this area')).toBeInTheDocument()
    })

    expect(postedPayloads.length).toBeGreaterThanOrEqual(3)
  })

  it('supports Hindi & Marathi localized area drawing labels cleanly', async () => {
    setAuthClientForTests({
      getSession: async () => ({
        data: { session: { access_token: 'fake-token', user: { id: 'u-hi', email: 'h@example.org' } } },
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
            email: 'h@example.org',
            display_name: 'Asha Kulkarni',
            preferred_language: 'hi',
            profile_complete: true,
            account_role: 'citizen',
          }),
          { status: 200 },
        )
      }
      if (url.includes('/api/v1/grievances?')) {
        return new Response(
          JSON.stringify({ counts: { total: 0, under_review: 0, in_progress: 0, resolved: 0, closed: 0 }, items: [] }),
          { status: 200 },
        )
      }
      if (url.endsWith('/api/v1/catalog/categories')) {
        return new Response(JSON.stringify(SAMPLE_CATEGORIES), { status: 200 })
      }
      if (url.endsWith('/api/v1/catalog/jurisdictions')) {
        return new Response('[]', { status: 200 })
      }
      return new Response('{}', { status: 404 })
    })

    render(<CitizenPortal />)
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'मेरी शिकायतें' })).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: 'मेरी शिकायतें' }))
    fireEvent.click(screen.getByRole('button', { name: 'मानचित्र पर दायरे में खोजें' }))
    fireEvent.click(screen.getByRole('button', { name: 'क्षेत्र चुनें (बहुभुज / आयत)' }))

    expect(screen.getByRole('button', { name: 'बहुभुज बनाएँ' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'आयत बनाएँ' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'इस क्षेत्र में खोजें' })).toBeDisabled()

    fireEvent.change(screen.getByLabelText('पोर्टल की भाषा चुनें'), { target: { value: 'mr' } })
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'बहुभुज काढा' })).toBeInTheDocument()
    })
    expect(screen.getByRole('button', { name: 'आयत काढा' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'या भागात शोधा' })).toBeInTheDocument()
  })
})
