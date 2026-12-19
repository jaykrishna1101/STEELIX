import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AdminDashboardPage } from '../features/admin/AdminDashboardPage'
import * as aiCase from '../features/ai-case'
import { CitizenPortal } from '../features/citizen-portal/CitizenPortal'
import { GrievanceDetailScreen } from '../features/citizen-portal/GrievanceDetailScreen'
import { LocaleProvider } from '../i18n/LocaleContext'
import * as googleTranslate from '../i18n/googleTranslate'
import * as adminApi from '../services/adminApi'
import {
  mapFriendlyAuthError,
  setAuthClientForTests,
  type MinimalAuthClient,
} from '../services/authService'
import { LokSunoApiError } from '../services/loksunoApi'
import * as loksunoApi from '../services/loksunoApi'
import { SupervisorDisputesPanel } from '../features/supervisor-review'
import type { CitizenProfile, GrievanceDetail, ResolutionFeedbackOverviewResponse } from '../types/citizen'

function makeMockAuthClient(overrides: Partial<MinimalAuthClient> = {}): MinimalAuthClient {
  return {
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
    signOut: vi.fn().mockResolvedValue({ error: null }),
    onAuthStateChange: vi.fn().mockReturnValue({
      data: { subscription: { unsubscribe: vi.fn() } },
    }),
    exchangeCodeForSession: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
    verifyOtp: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
    ...overrides,
  }
}

describe('LokSuno Handoff Regressions (U/O/A)', () => {
  beforeEach(() => {
    window.localStorage.clear()
    window.history.replaceState({}, '', '/')
  })

  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    setAuthClientForTests(null)
    googleTranslate.resetGoogleTranslateStateForTests()
    window.localStorage.clear()
    window.history.replaceState({}, '', '/')
  })

  it('U11: classifies invalid-email messages as invalid_email without swallowing into expired_or_invalid', () => {
    const emailErr = mapFriendlyAuthError(new Error('Unable to validate email address: invalid format'))
    expect(emailErr.code).toBe('invalid_email')

    const otpErr = mapFriendlyAuthError(new Error('Token has expired or is invalid'))
    expect(otpErr.code).toBe('expired_or_invalid')
  })

  it('U01/U02/U04: GrievanceDetailScreen filters post-res attachments, uses officer note only, and retries verify error', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input)
      if (url.includes('/resolution-feedback')) {
        const overview: ResolutionFeedbackOverviewResponse = {
          grievance_id: 'grv-1',
          tracking_ref: 'LS-2026-RES1',
          canonical_status: 'RESOLVED',
          eligible_for_feedback: true,
          eligible_for_dispute: true,
          feedback: {
            id: 'fb-1',
            grievance_id: 'grv-1',
            grievance_status_at_submission: 'RESOLVED',
            rating: 2,
            resolution_confirmed: false,
            feedback_comment: 'Citizen feedback note that must not become officer note',
            created_at: '2026-12-03T12:00:00Z',
          },
          disputes: [],
          has_active_dispute: false,
          o3_integration_status: 'PENDING_O3_ENGINE',
        }
        return new Response(JSON.stringify(overview), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      return new Response(JSON.stringify({ events: [] }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    })

    const detail: GrievanceDetail = {
      id: 'grv-1',
      tracking_ref: 'LS-2026-RES1',
      title: 'Burst water pipe near Main Chowk',
      description: 'Water main leaking heavily outside school gate.',
      category_id: 'CAT-WATER-01',
      category_name: 'Water Supply',
      subcategory: 'Pipe Leakage',
      department_name: 'Water Supply Department',
      taluka_name: 'Nanded',
      locality: 'Main Chowk',
      canonical_status: 'RESOLVED',
      status_label: 'Resolved',
      priority: 'HIGH',
      is_sensitive: false,
      identity_hiding: false,
      sla_days: 5,
      sla_due_at: '2026-12-08T10:00:00Z',
      location: { location_source: 'LOCALITY_FALLBACK' },
      attachments: [
        {
          id: 'att-pre',
          grievance_id: 'grv-1',
          original_filename: 'before.jpg',
          verified_mime_type: 'image/jpeg',
          file_size_bytes: 1200,
          sha256: 'a'.repeat(64),
          scan_status: 'CLEAN',
          visibility: 'CASE_RESTRICTED',
          exif_stripped: true,
          created_at: '2026-12-01T08:00:00Z',
        },
        {
          id: 'att-post',
          grievance_id: 'grv-1',
          original_filename: 'after_fix.jpg',
          verified_mime_type: 'image/jpeg',
          file_size_bytes: 1500,
          sha256: 'b'.repeat(64),
          scan_status: 'CLEAN',
          visibility: 'CASE_RESTRICTED',
          exif_stripped: true,
          created_at: '2026-12-03T09:05:00Z',
        },
      ],
      status_history: [
        {
          id: 'h-1',
          from_status: null,
          to_status: 'SUBMITTED',
          to_status_label: 'Submitted',
          actor_kind: 'citizen',
          reason_code: 'INTAKE',
          safe_note: 'Citizen submitted complaint',
          created_at: '2026-12-01T08:00:00Z',
        },
        {
          id: 'h-2',
          from_status: 'IN_PROGRESS',
          to_status: 'RESOLVED',
          to_status_label: 'Resolved',
          actor_kind: 'officer',
          reason_code: 'REPAIRED',
          safe_note: 'Replaced damaged joint sleeve at Main Chowk.',
          created_at: '2026-12-03T09:00:00Z',
        },
      ],
      created_at: '2026-12-01T08:00:00Z',
      updated_at: '2026-12-03T09:00:00Z',
    }

    const verifySpy = vi
      .spyOn(aiCase, 'verifyResolutionWithAi')
      .mockRejectedValueOnce(new Error('AI verification endpoint temporarily overloaded'))
      .mockResolvedValueOnce({
        grievance_id: 'grv-1',
        resolution_summary: 'Replaced damaged joint sleeve at Main Chowk.',
        addressed_points: ['Officer resolution note shares issue terms'],
        unresolved_points: [],
        citizen_explanation: 'Deterministic checklist comparison complete.',
        recommends_reopen_or_dispute: false,
        confidence: 0.65,
        official_status_changed: false,
      })

    render(
      <LocaleProvider>
        <GrievanceDetailScreen
          detail={detail}
          isLoading={false}
          errorMessage={null}
          justSubmitted={false}
          showResolutionFeedback={true}
          onBack={vi.fn()}
          onRetry={vi.fn()}
        />
      </LocaleProvider>,
    )

    fireEvent.click(screen.getByRole('button', { name: /Compare Resolution Checklist/i }))
    expect(await screen.findByText(/AI verification endpoint temporarily overloaded/i)).toBeInTheDocument()

    const retryBtn = screen.getByRole('button', { name: /Retry Verification/i })
    fireEvent.click(retryBtn)

    await waitFor(() => {
      expect(verifySpy).toHaveBeenCalledTimes(2)
    })
    const secondCallArg = verifySpy.mock.calls[1][0]
    expect(secondCallArg.officer_resolution_notes).toBe(
      'Replaced damaged joint sleeve at Main Chowk.',
    )
    expect(secondCallArg.resolution_evidence_attached).toBe(true)
    expect(await screen.findByText(/Non-binding deterministic check/i)).toBeInTheDocument()
    expect(screen.queryByText(/65%/i)).not.toBeInTheDocument()
  })

  it('U06 & U07: retains session + shows error when signOut fails and fences delayed profile responses across account switch', async () => {
    window.history.replaceState({}, '', '/portal')
    let authCallback: ((event: string, session: unknown) => void) | undefined
    setAuthClientForTests(
      makeMockAuthClient({
        getSession: vi.fn().mockResolvedValue({
          data: { session: { user: { id: 'user-a', email: 'a@example.com' }, access_token: 'tok-a' } },
          error: null,
        }),
        signOut: vi.fn().mockResolvedValue({ error: new Error('Sign out API unreachable') }),
        onAuthStateChange: vi.fn().mockImplementation((cb) => {
          authCallback = cb
          return { data: { subscription: { unsubscribe: vi.fn() } } }
        }),
      }),
    )

    const resolveHolder: { fn: ((val: CitizenProfile) => void) | null } = { fn: null }
    vi.spyOn(adminApi, 'verifyAdminMe').mockRejectedValue(
      new LokSunoApiError(403, 'Not admin'),
    )
    vi.spyOn(loksunoApi, 'checkIsActiveOfficer').mockResolvedValue(false)
    vi.spyOn(loksunoApi, 'fetchCategoryCatalog').mockResolvedValue([])
    vi.spyOn(loksunoApi, 'fetchJurisdictionCatalog').mockResolvedValue([])
    vi.spyOn(loksunoApi, 'fetchMyGrievances').mockResolvedValue({
      counts: { total: 0, under_review: 0, in_progress: 0, resolved: 0, closed: 0 },
      items: [],
    })
    let profileCalls = 0
    vi.spyOn(loksunoApi, 'fetchMyProfile').mockImplementation(async () => {
      profileCalls += 1
      if (profileCalls > 1) {
        return {
          id: 'user-b',
          email: 'b@example.com',
          display_name: 'Account B User',
          preferred_language: 'en',
          profile_complete: true,
          account_role: 'citizen',
          created_at: '2026-12-01T00:00:00Z',
          updated_at: '2026-12-01T00:00:00Z',
        }
      }
      return await new Promise<CitizenProfile>((resolve) => {
        resolveHolder.fn = resolve
      })
    })

    render(<CitizenPortal />)
    await waitFor(() => {
      expect(loksunoApi.fetchMyProfile).toHaveBeenCalledTimes(1)
    })

    // Switch immediately to Account B before Account A resolves
    authCallback?.('SIGNED_IN', {
      user: { id: 'user-b', email: 'b@example.com' },
      access_token: 'tok-b',
    })

    expect(await screen.findByText(/Account B User/i)).toBeInTheDocument()

    // Late resolution from Account A must NOT overwrite Account B
    resolveHolder.fn?.({
      id: 'user-a',
      email: 'a@example.com',
      display_name: 'Stale Account A User',
      preferred_language: 'en',
      profile_complete: true,
      account_role: 'citizen',
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
    })
    await Promise.resolve()
    expect(screen.queryByText(/Stale Account A User/i)).not.toBeInTheDocument()

    // Sign out failure keeps user inside portal and shows banner
    fireEvent.click(screen.getByRole('button', { name: /User menu/i }))
    fireEvent.click(screen.getByRole('menuitem', { name: /Sign Out/i }))
    expect(
      await screen.findByText(/We could not complete email authentication right now/i),
    ).toBeInTheDocument()
    expect(screen.getByText(/Account B User/i)).toBeInTheDocument()
  })

  it('A01: distinguishes 503 retryable session check failure from 403 and keeps authorized state when options fail', async () => {
    vi.spyOn(adminApi, 'verifyAdminMe')
      .mockRejectedValueOnce(new LokSunoApiError(503, 'Service unavailable'))
      .mockResolvedValueOnce({ is_admin: true, user_id: 'adm-1', email: 'admin@loksuno.gov' })
    vi.spyOn(adminApi, 'fetchAdminOptions').mockRejectedValue(new Error('Options API down'))
    vi.spyOn(adminApi, 'fetchAdminSummary').mockResolvedValue({
      total_users: 10,
      total_officers: 3,
      active_officers: 2,
    })
    vi.spyOn(adminApi, 'fetchAdminUsers').mockResolvedValue({
      total: 0,
      limit: 20,
      offset: 0,
      items: [],
    })

    render(<AdminDashboardPage />)
    expect(await screen.findByText(/Unable to Verify Administrator Session/i)).toBeInTheDocument()
    expect(screen.queryByText(/Access Denied/i)).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /^Retry verification$/i }))
    expect(
      await screen.findByRole('heading', { level: 1, name: /^People$/i }),
    ).toBeInTheDocument()
    expect(await screen.findByText(/Options API down/i)).toBeInTheDocument()
  })

  it('A04: cleans up failed Google Translate script for retry and suppresses translation on staff/admin routes', async () => {
    const firstPromise = googleTranslate.loadGoogleWebsiteTranslator()
    const failedScript = document.getElementById('loksuno-google-translate-script')
    expect(failedScript).not.toBeNull()
    failedScript?.dispatchEvent(new Event('error'))
    expect(await firstPromise).toBe(false)
    expect(document.getElementById('loksuno-google-translate-script')).toBeNull()

    // Retry appends fresh script cleanly
    const secondPromise = googleTranslate.loadGoogleWebsiteTranslator()
    const retryScript = document.getElementById('loksuno-google-translate-script')
    expect(retryScript).not.toBeNull()
    window.google = {
      translate: {
        TranslateElement: function () {
          return {}
        } as unknown as NonNullable<NonNullable<typeof window.google>['translate']>['TranslateElement'],
      },
    }
    window.__loksunoGoogleTranslateInit?.()
    expect(await secondPromise).toBe(true)

    // Staff & admin routes suppress Google Website Translator activation even when stored
    window.localStorage.setItem('loksuno.google_indian_language', 'bn')
    window.history.replaceState({}, '', '/officer/queue')
    const activateSpy = vi.spyOn(googleTranslate, 'activateGoogleIndianTranslation')
    const clearSpy = vi.spyOn(googleTranslate, 'clearGoogleTranslation')

    render(
      <LocaleProvider>
        <div>Staff Workspace</div>
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(clearSpy).toHaveBeenCalled()
    })
    expect(activateSpy).not.toHaveBeenCalled()
  })

  it('U05: SupervisorDisputesPanel fetches disputes and adjudicates ACCEPT_REOPEN via backend endpoints', async () => {
    setAuthClientForTests(
      makeMockAuthClient({
        getSession: vi.fn().mockResolvedValue({
          data: { session: { access_token: 'sup-tok', user: { id: 'sup-1', email: 'sup@gov.in' } } },
          error: null,
        }),
      }),
    )

    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            filter_mode: 'pending',
            total: 1,
            items: [
              {
                dispute_id: 'disp-1',
                grievance_id: 'g-1',
                tracking_ref: 'LS-2026-DISP9',
                title: 'Leak continues near ward 4',
                grievance_status: 'RESOLVED',
                grievance_status_at_dispute: 'RESOLVED',
                dispute_reason: 'WORK_NOT_DONE',
                supporting_explanation: 'Water still pooling at gate.',
                review_status: 'PENDING',
                department_id: 'dept-water',
                department_name: 'Water Supply',
                taluka_name: 'Nanded',
                review_decision_note: null,
                related_status_history_id: null,
                reviewed_at: null,
                created_at: '2026-12-06T09:00:00Z',
              },
            ],
          }),
          { status: 200 },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            dispute_id: 'disp-1',
            grievance_id: 'g-1',
            tracking_ref: 'LS-2026-DISP9',
            decision: 'ACCEPT_REOPEN',
            review_status: 'ACCEPTED_REOPENED',
            from_status: 'RESOLVED',
            to_status: 'REOPENED',
            status_label: 'Reopened',
            status_history_id: 'hist-9',
            reviewed_at: '2026-12-06T10:00:00Z',
            updated_at: '2026-12-06T10:00:00Z',
          }),
          { status: 200 },
        ),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ filter_mode: 'pending', total: 0, items: [] }), {
          status: 200,
        }),
      )

    render(
      <LocaleProvider isAuthenticated>
        <SupervisorDisputesPanel />
      </LocaleProvider>,
    )

    expect(await screen.findByText('Leak continues near ward 4')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Adjudicate dispute/i }))
    fireEvent.change(screen.getByLabelText(/Decision rationale/i), {
      target: { value: 'Verified recurring leakage during field call.' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Accept & reopen grievance/i }))

    expect(await screen.findByRole('status')).toHaveTextContent(/LS-2026-DISP9/)
    expect(String(fetchSpy.mock.calls[0][0])).toContain('/api/v1/supervisor/disputes')
    expect(String(fetchSpy.mock.calls[1][0])).toContain('/api/v1/supervisor/disputes/disp-1/decision')
  })
})
