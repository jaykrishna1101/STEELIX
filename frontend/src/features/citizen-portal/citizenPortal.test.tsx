import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { CitizenPortal } from './CitizenPortal'
import { setAuthClientForTests } from '../../services/authService'

describe('LokSuno Phase 1 Citizen Portal End-to-End UI Flow', () => {
  afterEach(() => {
    cleanup()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
  })

  it('guides first-time profile setup -> dashboard -> manual grievance submission -> my grievances -> details', async () => {
    setAuthClientForTests({
      signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
      getSession: vi.fn().mockResolvedValue({
        data: {
          session: {
            access_token: 'mock-access-token',
            user: {
              id: '00000000-0000-4000-8000-000000000201',
              email: 'citizen.flow@example.com',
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

    let savedProfile = {
      id: '00000000-0000-4000-8000-000000000201',
      email: 'citizen.flow@example.com',
      display_name: null as string | null,
      preferred_language: 'en' as 'en' | 'hi' | 'mr',
      profile_complete: false,
      account_role: 'citizen' as const,
    }

    const storedGrievances: Array<{
      id: string
      tracking_ref: string
      title: string
      description: string
      category_id: string
      category_name: string
      subcategory: string
      department_name: string
      taluka_name: string
      locality: string
      canonical_status: string
      status_label: string
      status_group: 'under_review'
      priority: 'HIGH'
      is_sensitive: boolean
      identity_hiding: boolean
      sla_days: number
      sla_due_at: string
      created_at: string
      updated_at: string
      status_history: Array<{
        id: string
        from_status: string | null
        to_status: string
        to_status_label: string
        actor_kind: string
        reason_code: string
        safe_note: string | null
        created_at: string
      }>
    }> = []

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      const method = (init?.method ?? 'GET').toUpperCase()

      if (url.endsWith('/api/v1/me/profile') && method === 'GET') {
        return new Response(JSON.stringify(savedProfile), { status: 200 })
      }
      if (url.endsWith('/api/v1/me/profile') && method === 'PUT') {
        const body = JSON.parse(String(init?.body)) as {
          display_name: string
          preferred_language: 'en' | 'hi' | 'mr'
        }
        savedProfile = {
          ...savedProfile,
          display_name: body.display_name,
          preferred_language: body.preferred_language,
          profile_complete: true,
        }
        return new Response(JSON.stringify(savedProfile), { status: 200 })
      }
      if (url.endsWith('/api/v1/catalog/categories')) {
        return new Response(
          JSON.stringify([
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
            {
              category_id: 'C004',
              category_name: 'Water Supply',
              subcategory: 'Irregular water supply',
              responsible_department_id: 'dept-2',
              responsible_department_code: 'D002',
              responsible_department_name: 'Water Supply Department',
              sla_days: 5,
              default_priority: 'MEDIUM',
              sensitive: false,
              identity_hiding: false,
            },
          ]),
          { status: 200 },
        )
      }
      if (url.endsWith('/api/v1/catalog/jurisdictions')) {
        return new Response(
          JSON.stringify([
            {
              id: 'jur-nanded',
              jurisdiction_code: 'TALUKA-NANDED',
              name: 'Nanded',
              jurisdiction_level: 'TALUKA',
            },
          ]),
          { status: 200 },
        )
      }
      if (url.endsWith('/api/v1/grievances') && method === 'POST') {
        const body = JSON.parse(String(init?.body)) as {
          title: string
          category_id: string
          subcategory: string
          description: string
          jurisdiction_id: string
          locality: string
        }
        const nowIso = '2026-11-28T10:00:00Z'
        const created = {
          id: 'g-1',
          tracking_ref: 'LS-2026-A1B2C3D4',
          title: body.title,
          description: body.description,
          category_id: body.category_id,
          category_name: 'Water Supply',
          subcategory: body.subcategory,
          department_name: 'Water Supply Department',
          taluka_name: 'Nanded',
          locality: body.locality,
          canonical_status: 'SUBMITTED',
          status_label: 'Submitted',
          status_group: 'under_review' as const,
          priority: 'HIGH' as const,
          is_sensitive: false,
          identity_hiding: false,
          sla_days: 3,
          sla_due_at: '2026-12-03T10:00:00Z',
          created_at: nowIso,
          updated_at: nowIso,
          status_history: [
            {
              id: 'hist-1',
              from_status: null,
              to_status: 'SUBMITTED',
              to_status_label: 'Submitted',
              actor_kind: 'citizen',
              reason_code: 'CITIZEN_SUBMITTED',
              safe_note: 'Grievance submitted via LokSuno citizen portal.',
              created_at: nowIso,
            },
          ],
        }
        storedGrievances.push(created)
        return new Response(JSON.stringify(created), { status: 201 })
      }
      if (url.includes('/api/v1/grievances?') && method === 'GET') {
        return new Response(
          JSON.stringify({
            counts: {
              total: storedGrievances.length,
              under_review: storedGrievances.length,
              in_progress: 0,
              resolved: 0,
              closed: 0,
            },
            items: storedGrievances,
          }),
          { status: 200 },
        )
      }
      if (url.endsWith('/api/v1/grievances/LS-2026-A1B2C3D4') && method === 'GET') {
        return new Response(JSON.stringify(storedGrievances[0]), { status: 200 })
      }
      return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404 })
    })

    render(<CitizenPortal />)

    // 1. First-time profile setup
    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: /Complete your citizen profile/i }),
      ).toBeInTheDocument()
    })
    expect(screen.getByDisplayValue('citizen.flow@example.com')).toHaveAttribute('readonly')

    fireEvent.change(screen.getByLabelText(/Full name/i), { target: { value: 'Rohan Kulkarni' } })
    fireEvent.click(screen.getByRole('button', { name: /Save & Continue to Dashboard/i }))

    // 2. Dashboard with Sahayak home hero + empty state + primary citizen nav actions + user menu Profile/Sign Out
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /How can we help you\?/i })).toBeInTheDocument()
    })
    expect(screen.getByText('Rohan Kulkarni')).toBeInTheDocument()
    expect(screen.getByText(/No grievances registered yet/i)).toBeInTheDocument()
    const navButtons = screen.getByRole('navigation', { name: 'Citizen navigation' }).querySelectorAll('button')
    expect(Array.from(navButtons).map((b) => b.textContent)).toEqual([
      'Home',
      'Report an issue',
      'My grievances',
    ])
    fireEvent.click(screen.getByRole('button', { name: 'User menu' }))
    expect(screen.getByRole('menuitem', { name: 'Profile' })).toBeInTheDocument()
    expect(screen.getByRole('menuitem', { name: 'Sign Out' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'User menu' }))

    // 3. Manual 4-step grievance form via inline secondary action
    fireEvent.click(screen.getByRole('button', { name: /Fill a grievance form instead/i }))
    await waitFor(() => {
      expect(screen.getByLabelText(/Complaint title/i)).toBeInTheDocument()
    })

    fireEvent.change(screen.getByLabelText(/Complaint title/i), {
      target: { value: 'Main water pipe burst near Shivaji Nagar' },
    })
    fireEvent.change(screen.getByLabelText(/^Category/i), { target: { value: 'Water Supply' } })
    fireEvent.change(screen.getByLabelText(/Subcategory/i), { target: { value: 'C003' } })

    // Derived read-only department shown cleanly
    expect(screen.getAllByText('Water Supply Department').length).toBeGreaterThanOrEqual(1)

    fireEvent.change(screen.getByLabelText(/Complaint description/i), {
      target: { value: 'Drinking water supply pipe burst near school gate since 6 AM today.' },
    })
    fireEvent.click(screen.getByRole('button', { name: /→ Continue/ }))

    fireEvent.change(screen.getByLabelText(/Taluka/i), { target: { value: 'jur-nanded' } })
    fireEvent.change(screen.getByLabelText(/Locality \/ Area/i), {
      target: { value: 'Shivaji Nagar' },
    })
    fireEvent.click(screen.getByRole('button', { name: /→ Continue/ }))
    // Step 3 (Supporting info) -> Step 4 (Review & Submit)
    fireEvent.click(screen.getByRole('button', { name: /→ Continue/ }))
    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(screen.getByRole('button', { name: /Submit Grievance/i }))

    // 4. Grievance Details view after creation
    await waitFor(() => {
      expect(screen.getAllByText(/LS-2026-A1B2C3D4/).length).toBeGreaterThanOrEqual(1)
    })
    expect(screen.getByRole('heading', { name: 'Main water pipe burst near Shivaji Nagar' })).toBeInTheDocument()
    expect(screen.getByText(/Grievance submitted via LokSuno citizen portal/i)).toBeInTheDocument()

    // 5. My Grievances list & filter tabs
    fireEvent.click(screen.getByRole('button', { name: 'My grievances' }))
    await waitFor(() => {
      expect(screen.getByText('Main water pipe burst near Shivaji Nagar')).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('tab', { name: 'Submitted / Under Review' }))
    await waitFor(() => {
      expect(screen.getByText('LS-2026-A1B2C3D4')).toBeInTheDocument()
    })

    // 6. AI draft prefill matches CategoryMasterItem.category_name/category_id without runtime error
    window.sessionStorage.setItem(
      'loksuno_ai_prefill_grievance_v1',
      JSON.stringify({
        title: 'Leaking street pipeline near Ward 4',
        description: 'Continuous water leakage reported along the main street feeder.',
        category_hint: 'Water Supply',
        locality: 'Shivaji Nagar',
      }),
    )
    fireEvent.click(screen.getAllByRole('button', { name: 'Report an issue' })[0])
    await waitFor(() => {
      expect(screen.getByDisplayValue('Leaking street pipeline near Ward 4')).toBeInTheDocument()
      expect((screen.getByLabelText(/Subcategory/i) as HTMLSelectElement).value).toBe('C003')
    })
  })
})
