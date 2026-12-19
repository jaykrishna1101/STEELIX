import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AccessibilityProvider } from '../accessibility/AccessibilityContext'
import { CitizenAuthPanel } from '../components/CitizenAuthPanel'
import { CitizenPortal } from '../features/citizen-portal/CitizenPortal'
import { LocaleProvider } from './LocaleContext'
import { setAuthClientForTests } from '../services/authService'
import {
  clearGoogleTranslation,
  resetGoogleTranslateStateForTests,
} from './googleTranslate'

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
            id: '00000000-0000-4000-8000-000000000301',
            email: 'multilingual@example.com',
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

describe('LokSuno LS-201 Multilingual Citizen Experience', () => {
  afterEach(() => {
    cleanup()
    setAuthClientForTests(null)
    resetGoogleTranslateStateForTests()
    window.localStorage.clear()
    document.cookie = 'googtrans=; path=/; max-age=0'
    document.documentElement.lang = 'en'
    window.history.replaceState({}, '', '/')
    vi.restoreAllMocks()
  })

  it('switches login page seamlessly between English, Hindi, Marathi, and additional Indian languages', async () => {
    setAuthClientForTests(createSignedOutAuthMock())
    render(
      <AccessibilityProvider>
        <LocaleProvider>
          <CitizenAuthPanel
            isVerifyingCallback={false}
            callbackError={null}
            onClearAuthFeedback={vi.fn()}
          />
        </LocaleProvider>
      </AccessibilityProvider>,
    )

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Send Login Link' })).toBeInTheDocument()
    })
    expect(document.documentElement.lang).toBe('en')

    const selector = screen.getByLabelText('Select portal language')

    // Switch to Hindi
    fireEvent.change(selector, { target: { value: 'hi' } })
    expect(document.documentElement.lang).toBe('hi')
    expect(screen.getByText('नागरिक शिकायत पोर्टल')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'लॉगिन लिंक भेजें' })).toBeInTheDocument()

    // Send Magic Link & verify Hindi confirmation message
    fireEvent.change(screen.getByLabelText(/ईमेल पता/), {
      target: { value: 'citizen@example.com' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'लॉगिन लिंक भेजें' }))
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'अपना ईमेल जांचें' })).toBeInTheDocument()
    })

    // Switch live to Marathi without page reload
    fireEvent.change(screen.getByLabelText('पोर्टल की भाषा चुनें'), { target: { value: 'mr' } })
    expect(document.documentElement.lang).toBe('mr')
    expect(screen.getByText('नागरिक तक्रार निवारण पोर्टल')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'तुमचा ईमेल तपासा' })).toBeInTheDocument()

    // Select an additional Google-translated Indian language (Tamil)
    fireEvent.change(screen.getByLabelText('पोर्टलची भाषा निवडा'), { target: { value: 'ta' } })
    expect(document.documentElement.lang).toBe('ta')
    // React renders English base copy cleanly for Google Website Translator
    expect(screen.getByRole('heading', { name: 'Check your email' })).toBeInTheDocument()
    expect(window.localStorage.getItem('loksuno.google_indian_language')).toBe('ta')
  })

  it('restores Supabase preferred_language on auth, persists header changes, and rolls back on API failure', async () => {
    setAuthClientForTests(createSignedInAuthMock())

    let failProfileUpdate = false
    let serverProfile = {
      id: '00000000-0000-4000-8000-000000000301',
      email: 'multilingual@example.com',
      display_name: 'Meera Deshmukh',
      preferred_language: 'mr' as 'en' | 'hi' | 'mr',
      profile_complete: true,
      account_role: 'citizen' as const,
    }

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      const method = (init?.method ?? 'GET').toUpperCase()

      if (url.endsWith('/api/v1/me/profile') && method === 'GET') {
        return new Response(JSON.stringify(serverProfile), { status: 200 })
      }
      if (url.endsWith('/api/v1/me/profile') && method === 'PUT') {
        if (failProfileUpdate) {
          return new Response(JSON.stringify({ detail: 'Database temporarily unavailable' }), {
            status: 500,
          })
        }
        const body = JSON.parse(String(init?.body)) as {
          display_name: string
          preferred_language: 'en' | 'hi' | 'mr'
        }
        serverProfile = {
          ...serverProfile,
          display_name: body.display_name,
          preferred_language: body.preferred_language,
        }
        return new Response(JSON.stringify(serverProfile), { status: 200 })
      }
      if (url.includes('/api/v1/grievances?') && method === 'GET') {
        return new Response(
          JSON.stringify({
            counts: { total: 1, under_review: 1, in_progress: 0, resolved: 0, closed: 0 },
            items: [
              {
                id: 'g-301',
                tracking_ref: 'LS-2026-MR301',
                title: 'Streetlight outage near Station Road',
                category_id: 'C010',
                category_name: 'Street Lighting',
                subcategory: 'Non-functional streetlight',
                department_name: 'Electrical Department',
                taluka_name: 'Nanded',
                locality: 'Vazirabad',
                canonical_status: 'SUBMITTED',
                status_label: 'Submitted',
                status_group: 'under_review',
                is_sensitive: false,
                sla_days: 4,
                sla_due_at: '2026-12-05T10:00:00Z',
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
              category_id: 'C010',
              category_name: 'Street Lighting',
              subcategory: 'Non-functional streetlight',
              responsible_department_id: 'dept-5',
              responsible_department_code: 'D005',
              responsible_department_name: 'Electrical Department',
              sla_days: 4,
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
      if (url.endsWith('/api/v1/grievances/LS-2026-MR301') && method === 'GET') {
        return new Response(
          JSON.stringify({
            id: 'g-301',
            tracking_ref: 'LS-2026-MR301',
            title: 'Streetlight outage near Station Road',
            description: 'Five streetlights have been out for 3 nights near Station Road.',
            category_id: 'C010',
            category_name: 'Street Lighting',
            subcategory: 'Non-functional streetlight',
            department_name: 'Electrical Department',
            taluka_name: 'Nanded',
            locality: 'Vazirabad',
            canonical_status: 'SUBMITTED',
            status_label: 'Submitted',
            priority: 'MEDIUM',
            is_sensitive: false,
            identity_hiding: false,
            sla_days: 4,
            sla_due_at: '2026-12-05T10:00:00Z',
            created_at: '2026-11-28T09:00:00Z',
            updated_at: '2026-11-28T09:00:00Z',
            status_history: [
              {
                id: 'hist-301',
                from_status: null,
                to_status: 'SUBMITTED',
                to_status_label: 'Submitted',
                actor_kind: 'citizen',
                reason_code: 'CITIZEN_SUBMITTED',
                safe_note: 'Grievance submitted via LokSuno citizen portal.',
                created_at: '2026-11-28T09:00:00Z',
              },
            ],
          }),
          { status: 200 },
        )
      }
      return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404 })
    })

    // Pre-auth local preference was English, but Supabase profile specifies Marathi ('mr')
    window.localStorage.setItem('loksuno.preauth_language', 'en')

    const { unmount } = render(<CitizenPortal />)

    // 1. Authenticated restore -> Marathi UI applied cleanly
    await waitFor(() => {
      expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
      expect(screen.getByText(/स्वागत आहे/i)).toBeInTheDocument()
      expect(screen.getByText('नोंदवली')).toBeInTheDocument()
    })
    expect(document.documentElement.lang).toBe('mr')
    // Preserves official catalog category & department names verbatim and shields identifiers with notranslate
    expect(screen.getByText('LokSuno')).toHaveClass('notranslate')
    expect(screen.getByText('LokSuno')).toHaveAttribute('translate', 'no')
    expect(screen.getByText('Meera Deshmukh')).toHaveClass('notranslate')
    expect(screen.getByText('LS-2026-MR301')).toHaveClass('notranslate')
    expect(screen.getByText('Streetlight outage near Station Road')).toHaveClass('notranslate')
    expect(screen.getByText('Street Lighting')).toHaveClass('notranslate')
    expect(screen.getByText('Electrical Department')).toHaveClass('notranslate')

    // Navigate to Detail screen in Marathi
    fireEvent.click(screen.getByRole('button', { name: 'तपशील पहा' }))
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'स्थिती इतिहास' })).toBeInTheDocument()
    })
    expect(screen.getByText('LokSuno नागरिक पोर्टलद्वारे तक्रार नोंदवली.')).toBeInTheDocument()

    // Navigate to New Grievance screen in Marathi
    fireEvent.click(screen.getByRole('button', { name: 'नवीन तक्रार' }))
    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: '1. तक्रारीचे स्वरूप आणि वर्गवारी निवडा' }),
      ).toBeInTheDocument()
      expect(screen.getByText('Street Lighting')).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: /घटना ठिकाण/i }))
    expect(screen.getByText('Nanded')).toBeInTheDocument()

    // Navigate to My Grievances in Marathi
    fireEvent.click(screen.getByRole('button', { name: 'माझ्या तक्रारी' }))
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'माझ्या तक्रारी' })).toBeInTheDocument()
    })

    // 2. Test API failure rollback: try switching from 'mr' to 'hi' while PUT fails
    failProfileUpdate = true
    fireEvent.change(screen.getByLabelText('पोर्टलची भाषा निवडा'), { target: { value: 'hi' } })
    await waitFor(() => {
      expect(
        screen.getByText(
          'तुमच्या प्रोफाइलवर भाषा पसंती अद्ययावत होऊ शकली नाही. मागील भाषा पुन्हा लागू केली आहे.',
        ),
      ).toBeInTheDocument()
    })
    expect(document.documentElement.lang).toBe('mr')
    expect(serverProfile.preferred_language).toBe('mr')

    // 3. Test successful save: switch to Hindi ('hi') with working backend
    failProfileUpdate = false
    fireEvent.change(screen.getByLabelText('पोर्टलची भाषा निवडा'), { target: { value: 'hi' } })
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'मेरी शिकायतें' })).toBeInTheDocument()
    })
    expect(document.documentElement.lang).toBe('hi')
    expect(serverProfile.preferred_language).toBe('hi')

    // Check Profile screen renders in Hindi cleanly
    fireEvent.click(screen.getByRole('button', { name: 'उपयोगकर्ता मेनू' }))
    fireEvent.click(screen.getByRole('menuitem', { name: 'प्रोफ़ाइल' }))
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'नागरिक प्रोफ़ाइल' })).toBeInTheDocument()
    })

    // 4. Simulate switching to a Google-translated language (Malayalam) and back to Marathi without reload
    // Verify injected Google Translate <font> wrappers and combo state are torn down cleanly
    const mockCombo = document.createElement('select')
    mockCombo.className = 'goog-te-combo'
    const optBlank = document.createElement('option')
    optBlank.value = ''
    const optMl = document.createElement('option')
    optMl.value = 'ml'
    mockCombo.append(optBlank, optMl)
    document.body.appendChild(mockCombo)
    document.documentElement.classList.add('translated-ltr')
    document.body.style.top = '40px'

    fireEvent.change(screen.getByLabelText('पोर्टल की भाषा चुनें'), { target: { value: 'ml' } })
    await waitFor(() => {
      expect(document.documentElement.lang).toBe('ml')
      expect(window.localStorage.getItem('loksuno.google_indian_language')).toBe('ml')
    })

    // Simulate Google Translate mutating a DOM node before user switches back to Marathi
    const fakeFont = document.createElement('font')
    fakeFont.style.verticalAlign = 'inherit'
    fakeFont.textContent = 'പ്രൊഫൈൽ'
    document.body.appendChild(fakeFont)

    fireEvent.change(screen.getByLabelText('Select portal language'), { target: { value: 'mr' } })
    await waitFor(() => {
      expect(document.documentElement.lang).toBe('mr')
      expect(screen.getByRole('heading', { name: 'नागरिक प्रोफाइल' })).toBeInTheDocument()
    })
    expect(mockCombo.value).toBe('')
    expect(document.documentElement.classList.contains('translated-ltr')).toBe(false)
    expect(document.body.style.top).toBe('')
    expect(document.querySelector('font[style*="vertical-align"]')).toBeNull()
    expect(window.localStorage.getItem('loksuno.google_indian_language')).toBeNull()

    mockCombo.remove()

    // Switch back to Hindi and save preference
    fireEvent.change(screen.getByLabelText('पोर्टलची भाषा निवडा'), { target: { value: 'hi' } })
    await waitFor(() => {
      expect(document.documentElement.lang).toBe('hi')
      expect(screen.getByRole('heading', { name: 'नागरिक प्रोफ़ाइल' })).toBeInTheDocument()
      expect(serverProfile.preferred_language).toBe('hi')
    })

    // 5. Simulate browser refresh & re-login -> restores saved Hindi preference from Supabase profile
    unmount()
    window.history.replaceState({}, '', '/portal')
    render(<CitizenPortal />)
    await waitFor(() => {
      expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
      expect(screen.getByText(/स्वागत है/i)).toBeInTheDocument()
      expect(screen.getByText('Meera Deshmukh')).toBeInTheDocument()
    })
    expect(document.documentElement.lang).toBe('hi')
  })

  it('clears googtrans cookies, classes, and Google <font> wrappers in clearGoogleTranslation()', () => {
    document.cookie = 'googtrans=/en/ml; path=/'
    document.documentElement.classList.add('translated-ltr')
    document.body.style.top = '40px'

    const combo = document.createElement('select')
    combo.className = 'goog-te-combo'
    combo.innerHTML = '<option value="">Select</option><option value="ml">Malayalam</option>'
    combo.value = 'ml'

    const injectedFont = document.createElement('font')
    injectedFont.setAttribute('style', 'vertical-align: inherit;')
    injectedFont.textContent = 'Translated node'
    const host = document.createElement('span')
    host.appendChild(injectedFont)

    document.body.append(combo, host)

    clearGoogleTranslation()

    expect(combo.value).toBe('')
    expect(document.documentElement.classList.contains('translated-ltr')).toBe(false)
    expect(document.body.style.top).toBe('')
    expect(host.querySelector('font')).toBeNull()
    expect(host.textContent).toBe('Translated node')
    expect(document.cookie).not.toContain('/en/ml')

    combo.remove()
    host.remove()
  })
})
