import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { StatusPill } from '../components/StatusPill'
import { CitizenPortal } from '../features/citizen-portal/CitizenPortal'
import { MyGrievancesScreen } from '../features/citizen-portal/MyGrievancesScreen'
import { NewGrievanceScreen } from '../features/citizen-portal/NewGrievanceScreen'
import { LocaleProvider } from '../i18n/LocaleContext'
import { setAuthClientForTests } from '../services/authService'
import { AccessibilityProvider } from './AccessibilityContext'
import { ACCESSIBILITY_STORAGE_KEY } from './accessibilityTypes'

const originalMatchMedia = Object.getOwnPropertyDescriptor(window, 'matchMedia')

function mockMatchMedia(prefersReduced: boolean) {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    configurable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: query.includes('prefers-reduced-motion') ? prefersReduced : false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  })
}

function restoreMatchMedia() {
  if (originalMatchMedia) {
    Object.defineProperty(window, 'matchMedia', originalMatchMedia)
  } else {
    delete (window as { matchMedia?: unknown }).matchMedia
  }
}

function createSignedOutAuthMock() {
  return {
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
    signOut: vi.fn().mockResolvedValue({ error: null }),
    onAuthStateChange: vi.fn().mockReturnValue({
      data: { subscription: { unsubscribe: vi.fn() } },
    }),
    exchangeCodeForSession: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
    verifyOtp: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
  }
}

function createSignedInAuthMock() {
  return {
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-access-token',
          user: {
            id: '00000000-0000-4000-8000-000000000401',
            email: 'a11y.citizen@example.com',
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
  }
}

function mockCitizenApi(preferredLanguage: 'en' | 'hi' | 'mr' = 'en') {
  let profilePutCount = 0
  const spy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = typeof input === 'string' ? input : input.toString()
    const method = (init?.method ?? 'GET').toUpperCase()

    if (url.endsWith('/api/v1/me/profile') && method === 'GET') {
      return new Response(
        JSON.stringify({
          id: '00000000-0000-4000-8000-000000000401',
          email: 'a11y.citizen@example.com',
          display_name: 'Asha Patil',
          preferred_language: preferredLanguage,
          profile_complete: true,
          account_role: 'citizen',
        }),
        { status: 200 },
      )
    }
    if (url.endsWith('/api/v1/me/profile') && method === 'PUT') {
      profilePutCount += 1
      return new Response(
        JSON.stringify({
          id: '00000000-0000-4000-8000-000000000401',
          email: 'a11y.citizen@example.com',
          display_name: 'Asha Patil',
          preferred_language: preferredLanguage,
          profile_complete: true,
          account_role: 'citizen',
        }),
        { status: 200 },
      )
    }
    if (url.includes('/api/v1/grievances?') && method === 'GET') {
      return new Response(
        JSON.stringify({
          counts: { total: 1, under_review: 1, in_progress: 0, resolved: 0, closed: 0 },
          items: [
            {
              id: 'g-a11y',
              tracking_ref: 'LS-2026-A11Y1',
              title: 'Open manhole cover on Station Road',
              category_id: 'C005',
              category_name: 'Roads & Drains',
              subcategory: 'Open manhole',
              department_name: 'Public Works Department',
              taluka_name: 'Nanded',
              locality: 'Vazirabad',
              canonical_status: 'SUBMITTED',
              status_label: 'Submitted',
              status_group: 'under_review',
              is_sensitive: false,
              sla_days: 3,
              sla_due_at: '2026-12-03T10:00:00Z',
              created_at: '2026-11-28T09:00:00Z',
              updated_at: '2026-11-28T09:00:00Z',
            },
          ],
        }),
        { status: 200 },
      )
    }
    if (url.endsWith('/api/v1/catalog/categories')) {
      return new Response(
        JSON.stringify([
          {
            category_id: 'C005',
            category_name: 'Roads & Drains',
            subcategory: 'Open manhole',
            responsible_department_id: 'dept-3',
            responsible_department_code: 'D003',
            responsible_department_name: 'Public Works Department',
            sla_days: 3,
            default_priority: 'HIGH',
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
    return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404 })
  })
  return { spy, getProfilePutCount: () => profilePutCount }
}

async function runAxeNoContrast(container: HTMLElement) {
  return axe.run(container, {
    rules: {
      // JSDOM does not render full CSS cascading stylesheets; visual contrast is verified separately
      'color-contrast': { enabled: false },
    },
  })
}

describe('LokSuno LS-203 Accessibility Controls & Compliance', () => {
  afterEach(() => {
    cleanup()
    setAuthClientForTests(null)
    window.localStorage.clear()
    document.documentElement.removeAttribute('data-text-size')
    document.documentElement.removeAttribute('data-high-contrast')
    document.documentElement.removeAttribute('data-reduced-motion')
    document.documentElement.lang = 'en'
    restoreMatchMedia()
    vi.restoreAllMocks()
  })

  it('respects OS reduced-motion preference by default and lets citizens override and persist locally across sessions', async () => {
    mockMatchMedia(true)
    setAuthClientForTests(createSignedInAuthMock())
    const api = mockCitizenApi('en')

    const { unmount } = render(<CitizenPortal />)

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /How can we help you\?/i })).toBeInTheDocument()
      expect(screen.getByText('Asha Patil')).toBeInTheDocument()
    })

    // System prefers-reduced-motion applied by default
    expect(document.documentElement.dataset.textSize).toBe('normal')
    expect(document.documentElement.dataset.highContrast).toBe('false')
    expect(document.documentElement.dataset.reducedMotion).toBe('true')

    // Open header Accessibility Settings dialog -> verify reduced motion, text size, contrast & zero PUT calls
    fireEvent.click(screen.getByRole('button', { name: 'Open accessibility display settings' }))
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Accessibility preferences' })).toBeInTheDocument()
    })

    // Select Large text size
    fireEvent.click(screen.getByRole('radio', { name: 'Large' }))
    expect(document.documentElement.dataset.textSize).toBe('large')
    expect(screen.getByText('Text size set to Large.')).toBeInTheDocument()

    // Toggle High contrast mode
    fireEvent.click(screen.getByRole('checkbox', { name: /High contrast mode/i }))
    expect(document.documentElement.dataset.highContrast).toBe('true')
    expect(screen.getByText('High contrast mode enabled.')).toBeInTheDocument()

    // Override system reduced motion to Allow standard motion
    fireEvent.click(screen.getByRole('radio', { name: 'Allow standard motion' }))
    expect(document.documentElement.dataset.reducedMotion).toBe('false')
    expect(screen.getByText('Motion preference set to Allow standard motion.')).toBeInTheDocument()

    // Local persistence only — zero backend profile PUT calls triggered
    expect(api.getProfilePutCount()).toBe(0)
    expect(JSON.parse(window.localStorage.getItem(ACCESSIBILITY_STORAGE_KEY) ?? '{}')).toEqual({
      textSize: 'large',
      highContrast: true,
      reducedMotion: 'allow',
    })

    // Unmount and remount to confirm restoration from localStorage
    unmount()
    render(<CitizenPortal />)
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /How can we help you\?/i })).toBeInTheDocument()
      expect(screen.getByText('Asha Patil')).toBeInTheDocument()
    })
    expect(document.documentElement.dataset.textSize).toBe('large')
    expect(document.documentElement.dataset.highContrast).toBe('true')
    expect(document.documentElement.dataset.reducedMotion).toBe('false')
  })

  it('manages dialog focus and Escape key behavior, route focus, and works in English, Hindi, and Marathi', async () => {
    mockMatchMedia(false)
    setAuthClientForTests(createSignedOutAuthMock())

    const { rerender } = render(<CitizenPortal />)

    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: 'Open accessibility display settings' }),
      ).toBeInTheDocument()
    })

    const trigger = screen.getByRole('button', { name: 'Open accessibility display settings' })
    fireEvent.click(trigger)

    const dialog = await screen.findByRole('dialog', { name: 'Accessibility preferences' })
    expect(dialog).toBeInTheDocument()
    await waitFor(() => {
      expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Close' }))
    })

    // Press Escape to close and restore focus to trigger
    fireEvent.keyDown(document, { key: 'Escape' })
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
      expect(document.activeElement).toBe(trigger)
    })

    // Verify translations & ARIA announcements in Hindi and Marathi
    fireEvent.change(screen.getByLabelText('Select portal language'), { target: { value: 'hi' } })
    const hiTrigger = screen.getByRole('button', { name: 'सुगम्यता और प्रदर्शन सेटिंग्स खोलें' })
    fireEvent.click(hiTrigger)
    expect(await screen.findByRole('dialog', { name: 'सुगम्यता प्राथमिकताएँ' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('radio', { name: 'बड़ा' }))
    expect(screen.getByText('अक्षर का आकार बड़ा सेट किया गया।')).toBeInTheDocument()
    fireEvent.keyDown(document, { key: 'Escape' })

    fireEvent.change(screen.getByLabelText('पोर्टल की भाषा चुनें'), { target: { value: 'mr' } })
    const mrTrigger = screen.getByRole('button', { name: 'सुलभता व प्रदर्शन सेटिंग्ज उघडा' })
    fireEvent.click(mrTrigger)
    expect(await screen.findByRole('dialog', { name: 'सुलभता प्राधान्ये' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('checkbox', { name: /उच्च कॉन्ट्रास्ट मोड/i }))
    expect(screen.getByText('उच्च कॉन्ट्रास्ट मोड सुरू केला आहे.')).toBeInTheDocument()
    fireEvent.keyDown(document, { key: 'Escape' })

    // Verify main route focus transition when signed in
    setAuthClientForTests(createSignedInAuthMock())
    mockCitizenApi('mr')
    rerender(<CitizenPortal key="signed-in" />)

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'नवीन तक्रार' })).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: 'नवीन तक्रार' }))
    await waitFor(() => {
      const main = document.getElementById('main-content')
      expect(document.activeElement).toBe(main)
    })
    expect(screen.getByRole('button', { name: 'नवीन तक्रार' })).toHaveAttribute(
      'aria-current',
      'page',
    )
  })

  it('connects form labels, required indicators, validation focus, and arrow-key tablist navigation', async () => {
    mockMatchMedia(false)
    setAuthClientForTests(createSignedInAuthMock())
    mockCitizenApi('en')

    const { container } = render(<CitizenPortal />)
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'User menu' })).toBeInTheDocument()
    })

    // Profile validation focuses invalid full name field
    fireEvent.click(screen.getByRole('button', { name: 'User menu' }))
    fireEvent.click(screen.getByRole('menuitem', { name: 'Profile' }))
    const nameInput = await screen.findByLabelText(/Full name/i)
    expect(nameInput).toHaveAttribute('aria-required', 'true')
    fireEvent.change(nameInput, { target: { value: 'A' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save Changes' }))
    await waitFor(() => {
      expect(nameInput).toHaveAttribute('aria-invalid', 'true')
      expect(document.activeElement).toBe(nameInput)
    })

    // New Grievance form focuses first invalid control on submit
    const { container: formContainer } = render(
      <AccessibilityProvider>
        <LocaleProvider>
          <NewGrievanceScreen
            categories={[
              {
                category_id: 'C005',
                category_name: 'Roads & Drains',
                subcategory: 'Open manhole',
                responsible_department_id: 'dept-3',
                responsible_department_code: 'D003',
                responsible_department_name: 'Public Works Department',
                sla_days: 3,
                default_priority: 'HIGH',
                sensitive: false,
                identity_hiding: false,
              },
            ]}
            jurisdictions={[
              {
                id: 'jur-nanded',
                jurisdiction_code: 'TALUKA-NANDED',
                name: 'Nanded',
                jurisdiction_level: 'TALUKA',
              },
            ]}
            catalogLoading={false}
            catalogError={null}
            onRetryCatalog={vi.fn()}
            onCreated={vi.fn()}
            onCancel={vi.fn()}
          />
        </LocaleProvider>
      </AccessibilityProvider>,
    )

    const titleField = screen.getByLabelText(/Complaint title/i)
    expect(titleField).toHaveAttribute('aria-required', 'true')
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }))
    expect(titleField).toHaveAttribute('aria-invalid', 'true')
    expect(document.activeElement).toBe(titleField)

    const formResults = await runAxeNoContrast(formContainer)
    expect(formResults.violations).toEqual([])

    // MyGrievances tablist ArrowRight keyboard navigation
    const onChangeFilter = vi.fn()
    render(
      <AccessibilityProvider>
        <LocaleProvider>
          <MyGrievancesScreen
            data={{
              counts: { total: 0, under_review: 0, in_progress: 0, resolved: 0, closed: 0 },
              items: [],
            }}
            activeFilter="all"
            isLoading={false}
            errorMessage={null}
            onChangeFilter={onChangeFilter}
            onRetry={vi.fn()}
            onOpenDetail={vi.fn()}
            onRaiseNew={vi.fn()}
          />
        </LocaleProvider>
      </AccessibilityProvider>,
    )

    const allTab = screen.getByRole('tab', { name: 'All' })
    allTab.focus()
    fireEvent.keyDown(allTab, { key: 'ArrowRight' })
    expect(onChangeFilter).toHaveBeenCalledWith('under_review')

    // Non-color SVG geometric symbol in StatusPill
    const { container: pillContainer } = render(
      <StatusPill canonicalStatus="RESOLVED" label="Resolved" />,
    )
    expect(pillContainer.querySelector('svg')).toHaveAttribute('aria-hidden', 'true')

    const portalResults = await runAxeNoContrast(container)
    expect(portalResults.violations).toEqual([])
  })

  it('passes automated axe-core structural checks on the Login screen', async () => {
    mockMatchMedia(false)
    setAuthClientForTests(createSignedOutAuthMock())
    const { container } = render(<CitizenPortal />)

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Sign In' })).toBeInTheDocument()
    })

    const results = await runAxeNoContrast(container)
    expect(results.violations).toEqual([])
  }, 15000)
})
