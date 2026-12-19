import { useCallback, useEffect, useRef, useState } from 'react'
import { AccessibilityProvider } from '../../accessibility/AccessibilityContext'
import { useAutoRefresh } from '../../hooks/useAutoRefresh'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { useLocale } from '../../i18n/localeContextState'
import { PortalLayout } from '../../layouts/PortalLayout'
import { CitizenLoginPage } from '../public/AuthPages'
import {
  getCanonicalPathForCitizenView,
  resolveCitizenRoute,
  validateSafeReturnPath,
} from '../../routes/routeRegistry'
import {
  classifyRoleLookupError,
  resolveAuthenticatedPortalRole,
} from '../../services/roleResolution'
import {
  mapFriendlyAuthError,
  processAuthCallbackAndRestoreSession,
  signOutCitizenSession,
  subscribeCitizenAuthState,
  type AuthActionError,
  type CitizenAuthSession,
} from '../../services/authService'
import {
  fetchCategoryCatalog,
  fetchGrievanceDetail,
  fetchJurisdictionCatalog,
  fetchMyGrievances,
  fetchMyProfile,
  LokSunoApiError,
  updateMyProfile,
} from '../../services/loksunoApi'
import type {
  CategoryMasterItem,
  CitizenProfile,
  GrievanceDetail,
  GrievanceFilterGroup,
  GrievanceListResponse,
  JurisdictionItem,
  LanguageCode,
  PortalRoute,
} from '../../types/citizen'
import { OPEN_NEW_GRIEVANCE_EVENT } from '../ai-support/grievanceDraftBridge'
import { CitizenSupportCompanion } from '../ai-support/CitizenSupportCompanion'
import { navigateSpa } from '../ai-support/tourEngine'
import { DashboardScreen } from './DashboardScreen'
import { GrievanceDetailScreen } from './GrievanceDetailScreen'
import { MyGrievancesScreen } from './MyGrievancesScreen'
import { NewGrievanceScreen } from './NewGrievanceScreen'
import { ProfileScreen } from './ProfileScreen'

function detectAuthCallbackInWindow(): boolean {
  if (typeof window === 'undefined') return false
  return (
    window.location.pathname.endsWith('/auth/callback') ||
    window.location.search.includes('code=') ||
    window.location.search.includes('token_hash=') ||
    window.location.search.includes('error=') ||
    window.location.hash.includes('access_token=') ||
    window.location.hash.includes('error=')
  )
}

interface PortalBridgeCallbacks {
  onAuthSessionChange: (authenticated: boolean) => void
  persistRef: React.MutableRefObject<((lang: LanguageCode) => Promise<void>) | null>
}

const CitizenPortalContent: React.FC<PortalBridgeCallbacks> = ({
  onAuthSessionChange,
  persistRef,
}) => {
  const { t, domResetEpoch, applyProfilePreference, resetOnSignOut } = useLocale()
  const tRef = useRef(t)
  useEffect(() => {
    tRef.current = t
  }, [t])

  const [authSession, setAuthSession] = useState<CitizenAuthSession | null>(null)
  const [isVerifyingCallback, setIsVerifyingCallback] = useState(() =>
    detectAuthCallbackInWindow(),
  )
  const [authCallbackError, setAuthCallbackError] = useState<AuthActionError | null>(null)

  const initialResolved =
    typeof window !== 'undefined'
      ? resolveCitizenRoute(window.location.pathname, window.location.search)
      : {
          view: 'dashboard' as const,
          trackingRef: null,
          voiceMode: false,
          settingsSection: 'profile',
          citizenViewIntent: false,
          canonicalPath: '/portal',
        }

  const [route, setRoute] = useState<PortalRoute>(() => {
    if (
      initialResolved.view === 'new_grievance' ||
      initialResolved.view === 'my_grievances' ||
      initialResolved.view === 'grievance_detail' ||
      initialResolved.view === 'profile' ||
      initialResolved.view === 'assistant' ||
      initialResolved.view === 'citizen_map'
    ) {
      return initialResolved.view
    }
    return 'dashboard'
  })

  const [routeChangeCount, setRouteChangeCount] = useState(0)
  const [routeAnnouncement, setRouteAnnouncement] = useState('')
  const [profile, setProfile] = useState<CitizenProfile | null>(null)
  const [profileLoading, setProfileLoading] = useState(false)
  const [profileError, setProfileError] = useState<string | null>(null)
  const [roleError, setRoleError] = useState<string | null>(null)
  const [roleCheckNonce, setRoleCheckNonce] = useState(0)
  const [signOutError, setSignOutError] = useState<string | null>(null)
  const sessionEpochRef = useRef(0)
  const activeUserIdRef = useRef<string | null>(null)
  const listReqSeqRef = useRef(0)
  const detailReqSeqRef = useRef(0)

  const [grievanceFilter, setGrievanceFilter] = useState<GrievanceFilterGroup>('all')
  const [grievanceList, setGrievanceList] = useState<GrievanceListResponse | null>(null)
  const [listLoading, setListLoading] = useState(false)
  const [listError, setListError] = useState<string | null>(null)

  const [categories, setCategories] = useState<CategoryMasterItem[]>([])
  const [jurisdictions, setJurisdictions] = useState<JurisdictionItem[]>([])
  const [catalogLoading, setCatalogLoading] = useState(false)
  const [catalogError, setCatalogError] = useState<string | null>(null)

  const [selectedRef, setSelectedRef] = useState<string | null>(initialResolved.trackingRef)
  const [detail, setDetail] = useState<GrievanceDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState<string | null>(null)
  const [justSubmittedRef, setJustSubmittedRef] = useState<string | null>(null)
  const [autoResumeDraft, setAutoResumeDraft] = useState(false)
  const [routeVoiceMode, setRouteVoiceMode] = useState<boolean>(initialResolved.voiceMode)

  useEffect(() => {
    if (typeof window === 'undefined') return
    const syncViewFromUrl = () => {
      const resolved = resolveCitizenRoute(window.location.pathname, window.location.search)
      setRouteVoiceMode(resolved.voiceMode)
      const nextRoute: PortalRoute =
        resolved.view === 'new_grievance' ||
        resolved.view === 'my_grievances' ||
        resolved.view === 'grievance_detail' ||
        resolved.view === 'profile' ||
        resolved.view === 'assistant' ||
        resolved.view === 'citizen_map'
          ? resolved.view
          : 'dashboard'
      setRoute(nextRoute)
      if (nextRoute === 'grievance_detail' && resolved.trackingRef) {
        setSelectedRef(resolved.trackingRef)
        setDetailError(null)
      } else if (nextRoute !== 'grievance_detail') {
        setSelectedRef(null)
        setDetail(null)
        setDetailError(null)
      }
    }
    window.addEventListener('popstate', syncViewFromUrl)
    return () => window.removeEventListener('popstate', syncViewFromUrl)
  }, [])

  const routeTitleForAnnouncement = useCallback((nextRoute: PortalRoute): string => {
    const tr = tRef.current
    switch (nextRoute) {
      case 'dashboard':
        return tr('nav.dashboard')
      case 'new_grievance':
        return tr('nav.newGrievance')
      case 'my_grievances':
        return tr('nav.myGrievances')
      case 'profile':
        return tr('nav.profile')
      case 'grievance_detail':
        return tr('grievanceDetail.statusHistoryHeading')
      case 'assistant':
        return tr('assistant.heading')
      case 'citizen_map':
        return tr('citizenMap.title')
    }
  }, [])

  const navigateTo = useCallback(
    (nextRoute: PortalRoute, explicitRef?: string | null) => {
      setRoute(nextRoute)
      if (typeof window !== 'undefined' && window.history?.pushState) {
        const currentUrl = `${window.location.pathname}${window.location.search}`
        const isSetupRoute = window.location.pathname.startsWith('/portal/setup')
        const targetBase = getCanonicalPathForCitizenView(
          nextRoute,
          explicitRef ?? selectedRef,
        )
        const currentParams = new URLSearchParams(window.location.search)
        const citizenIntent = currentParams.get('view') === 'citizen'
        const parsedTarget = new URL(targetBase, window.location.origin)
        if (citizenIntent && !parsedTarget.searchParams.has('view')) {
          parsedTarget.searchParams.set('view', 'citizen')
        }
        const nextUrl = `${parsedTarget.pathname}${parsedTarget.search}${window.location.hash}`
        if (!isSetupRoute && currentUrl !== `${parsedTarget.pathname}${parsedTarget.search}`) {
          window.history.pushState({}, '', nextUrl)
        }
      }
      setRouteChangeCount((prev) => prev + 1)
      setRouteAnnouncement(
        tRef.current('accessibility.announcements.routeChanged', {
          page: routeTitleForAnnouncement(nextRoute),
        }),
      )
    },
    [routeTitleForAnnouncement, selectedRef],
  )

  useEffect(() => {
    const handleAgentOpenNewGrievance = (event: Event) => {
      event.preventDefault()
      setJustSubmittedRef(null)
      setAutoResumeDraft(false)
      navigateTo('new_grievance')
      if (typeof window !== 'undefined') {
        window.history.replaceState({}, '', '/portal?view=new_grievance')
      }
    }
    window.addEventListener(OPEN_NEW_GRIEVANCE_EVENT, handleAgentOpenNewGrievance)
    return () => {
      window.removeEventListener(OPEN_NEW_GRIEVANCE_EVENT, handleAgentOpenNewGrievance)
    }
  }, [navigateTo])

  useEffect(() => {
    onAuthSessionChange(Boolean(authSession?.isAuthenticated))
  }, [authSession?.isAuthenticated, onAuthSessionChange])

  useEffect(() => {
    if (authSession?.isAuthenticated && profile?.profile_complete && profile.display_name) {
      const displayName = profile.display_name
      persistRef.current = async (nextLang: LanguageCode) => {
        const updated = await updateMyProfile({
          display_name: displayName,
          preferred_language: nextLang,
        })
        setProfile(updated)
      }
    } else {
      persistRef.current = null
    }
  }, [authSession?.isAuthenticated, profile, persistRef])

  const resetAuthenticatedData = useCallback(() => {
    sessionEpochRef.current += 1
    listReqSeqRef.current += 1
    detailReqSeqRef.current += 1
    setProfile(null)
    setProfileError(null)
    setRoleError(null)
    setSignOutError(null)
    setGrievanceList(null)
    setListError(null)
    setCategories([])
    setJurisdictions([])
    setCatalogError(null)
    setSelectedRef(null)
    setDetail(null)
    setDetailError(null)
    setJustSubmittedRef(null)
    setAutoResumeDraft(false)
    setRoute('dashboard')
    setRouteChangeCount(0)
    setRouteAnnouncement('')
  }, [])

  const handleApiFailure = useCallback(
    (err: unknown, fallbackMessage: string): string => {
      if (err instanceof LokSunoApiError) {
        if (err.status === 401) {
          void signOutCitizenSession().then((res) => {
            if (!res.ok) {
              setSignOutError(res.error?.message || 'Session expired, but local sign-out did not complete.')
              return
            }
            activeUserIdRef.current = null
            setAuthSession(null)
            resetAuthenticatedData()
            resetOnSignOut()
          })
          return tRef.current('common.sessionExpired')
        }
        if (err.status === 0) {
          return tRef.current('common.serverUnreachable')
        }
        return err.message
      }
      return fallbackMessage
    },
    [resetAuthenticatedData, resetOnSignOut],
  )

  const loadProfile = useCallback(async () => {
    const startEpoch = sessionEpochRef.current
    const startUserId = activeUserIdRef.current
    setProfileLoading(true)
    setProfileError(null)
    try {
      const loaded = await fetchMyProfile()
      if (startEpoch !== sessionEpochRef.current || activeUserIdRef.current !== startUserId) {
        return
      }
      setProfile(loaded)
      applyProfilePreference(loaded.preferred_language)
    } catch (err) {
      if (startEpoch !== sessionEpochRef.current || activeUserIdRef.current !== startUserId) {
        return
      }
      setProfileError(handleApiFailure(err, tRef.current('portal.loadProfileError')))
    } finally {
      if (startEpoch === sessionEpochRef.current && activeUserIdRef.current === startUserId) {
        setProfileLoading(false)
      }
    }
  }, [applyProfilePreference, handleApiFailure])

  const loadGrievances = useCallback(
    async (filterValue: GrievanceFilterGroup, silent = false) => {
      const startEpoch = sessionEpochRef.current
      const startUserId = activeUserIdRef.current
      const reqSeq = ++listReqSeqRef.current
      if (!silent) {
        setListLoading(true)
        setListError(null)
      }
      try {
        const res = await fetchMyGrievances(filterValue)
        if (
          startEpoch !== sessionEpochRef.current ||
          activeUserIdRef.current !== startUserId ||
          reqSeq !== listReqSeqRef.current
        ) {
          return
        }
        setGrievanceList(res)
      } catch (err) {
        if (
          startEpoch !== sessionEpochRef.current ||
          activeUserIdRef.current !== startUserId ||
          reqSeq !== listReqSeqRef.current
        ) {
          return
        }
        if (!silent) {
          setListError(handleApiFailure(err, tRef.current('portal.loadGrievancesError')))
        }
      } finally {
        if (
          !silent &&
          startEpoch === sessionEpochRef.current &&
          activeUserIdRef.current === startUserId &&
          reqSeq === listReqSeqRef.current
        ) {
          setListLoading(false)
        }
      }
    },
    [handleApiFailure],
  )

  const loadCatalogs = useCallback(async () => {
    const startEpoch = sessionEpochRef.current
    const startUserId = activeUserIdRef.current
    setCatalogLoading(true)
    setCatalogError(null)
    try {
      const [cats, juris] = await Promise.all([
        fetchCategoryCatalog(),
        fetchJurisdictionCatalog(),
      ])
      if (startEpoch !== sessionEpochRef.current || activeUserIdRef.current !== startUserId) {
        return
      }
      setCategories(cats)
      setJurisdictions(juris)
    } catch (err) {
      if (startEpoch !== sessionEpochRef.current || activeUserIdRef.current !== startUserId) {
        return
      }
      setCatalogError(handleApiFailure(err, tRef.current('portal.loadCatalogError')))
    } finally {
      if (startEpoch === sessionEpochRef.current && activeUserIdRef.current === startUserId) {
        setCatalogLoading(false)
      }
    }
  }, [handleApiFailure])

  const loadDetail = useCallback(
    async (refOrId: string, silent = false) => {
      const startEpoch = sessionEpochRef.current
      const startUserId = activeUserIdRef.current
      const reqSeq = ++detailReqSeqRef.current
      if (!silent) {
        setDetailLoading(true)
        setDetailError(null)
      }
      try {
        const loaded = await fetchGrievanceDetail(refOrId)
        if (
          startEpoch !== sessionEpochRef.current ||
          activeUserIdRef.current !== startUserId ||
          reqSeq !== detailReqSeqRef.current
        ) {
          return
        }
        setDetail(loaded)
      } catch (err) {
        if (
          startEpoch !== sessionEpochRef.current ||
          activeUserIdRef.current !== startUserId ||
          reqSeq !== detailReqSeqRef.current
        ) {
          return
        }
        if (!silent) {
          setDetailError(handleApiFailure(err, tRef.current('portal.loadDetailError')))
        }
      } finally {
        if (
          !silent &&
          startEpoch === sessionEpochRef.current &&
          activeUserIdRef.current === startUserId &&
          reqSeq === detailReqSeqRef.current
        ) {
          setDetailLoading(false)
        }
      }
    },
    [handleApiFailure],
  )

  const handleSilentPortalRefresh = useCallback(async () => {
    if (!authSession?.isAuthenticated) return
    if (route === 'dashboard') {
      await loadGrievances('all', true)
    } else if (route === 'my_grievances') {
      await loadGrievances(grievanceFilter, true)
    } else if (route === 'grievance_detail' && selectedRef) {
      await loadDetail(selectedRef, true)
    }
  }, [authSession?.isAuthenticated, grievanceFilter, loadDetail, loadGrievances, route, selectedRef])

  useAutoRefresh(
    handleSilentPortalRefresh,
    Boolean(
      authSession?.isAuthenticated &&
        (route === 'dashboard' || route === 'my_grievances' || (route === 'grievance_detail' && selectedRef)),
    ),
    10000,
  )

  useEffect(() => {
    let active = true
    let callbackPending = detectAuthCallbackInWindow()

    const safetyTimer = window.setTimeout(() => {
      if (active) {
        setIsVerifyingCallback(false)
      }
    }, 6000)

    void processAuthCallbackAndRestoreSession()
      .then((res) => {
        callbackPending = false
        if (!active) return
        setIsVerifyingCallback(false)
        if (res.session) {
          activeUserIdRef.current = res.session.userId
          setAuthSession(res.session)
        }
        if (res.callbackOutcome === 'signed_in' && res.session) {
          setAuthCallbackError(null)
          let pendingReturn: string | null = null
          if (typeof window !== 'undefined') {
            try {
              const raw = window.sessionStorage.getItem('loksuno_pending_auth_return_to')
              window.sessionStorage.removeItem('loksuno_pending_auth_return_to')
              pendingReturn = validateSafeReturnPath(raw, 'citizen')
            } catch {
              pendingReturn = null
            }
          }
          if (pendingReturn && typeof window !== 'undefined') {
            window.history.replaceState({}, '', pendingReturn)
            const resolved = resolveCitizenRoute(
              new URL(pendingReturn, window.location.origin).pathname,
              new URL(pendingReturn, window.location.origin).search,
            )
            setRouteVoiceMode(resolved.voiceMode)
            if (
              resolved.view === 'new_grievance' ||
              resolved.view === 'my_grievances' ||
              resolved.view === 'grievance_detail' ||
              resolved.view === 'profile' ||
              resolved.view === 'assistant' ||
              resolved.view === 'citizen_map'
            ) {
              setRoute(resolved.view)
              if (resolved.view === 'grievance_detail' && resolved.trackingRef) {
                setSelectedRef(resolved.trackingRef)
              }
            } else {
              setRoute('dashboard')
            }
          } else {
            setRoute('dashboard')
          }
        } else if (res.callbackOutcome === 'error' && res.error) {
          setAuthCallbackError(res.error)
        }
      })
      .catch((err) => {
        callbackPending = false
        if (!active) return
        setIsVerifyingCallback(false)
        setAuthCallbackError(mapFriendlyAuthError(err instanceof Error ? err : null))
      })
      .finally(() => {
        window.clearTimeout(safetyTimer)
        if (active) {
          setIsVerifyingCallback(false)
        }
      })

    const unsubscribe = subscribeCitizenAuthState((nextSession) => {
      if (!active || callbackPending) return
      const nextUid = nextSession?.userId ?? null
      const prevUid = activeUserIdRef.current
      if (!nextSession || (prevUid && nextUid && prevUid !== nextUid)) {
        activeUserIdRef.current = nextUid
        resetAuthenticatedData()
        if (!nextSession) {
          resetOnSignOut()
        }
      } else if (!prevUid && nextUid) {
        activeUserIdRef.current = nextUid
        sessionEpochRef.current += 1
      }
      setAuthSession(nextSession)
    })

    return () => {
      active = false
      window.clearTimeout(safetyTimer)
      unsubscribe()
    }
  }, [resetAuthenticatedData, resetOnSignOut])

  useEffect(() => {
    if (!authSession?.isAuthenticated) return
    let active = true
    const params =
      typeof window !== 'undefined' ? new URLSearchParams(window.location.search) : null
    const stayInCitizenView = params?.get('view') === 'citizen'

    if (!stayInCitizenView) {
      void resolveAuthenticatedPortalRole()
        .then((resolvedRole) => {
          if (!active) return
          setRoleError(null)
          if (resolvedRole === 'admin' && typeof window !== 'undefined') {
            window.location.assign('/admin')
          } else if (resolvedRole === 'officer' && typeof window !== 'undefined') {
            window.location.assign('/officer')
          }
        })
        .catch((err) => {
          if (!active) return
          const classified = classifyRoleLookupError(err)
          if (classified.kind !== 'unauthenticated') {
            setRoleError(classified.message)
          }
        })
    }

    const timer = window.setTimeout(() => {
      void loadProfile()
    }, 0)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [authSession?.isAuthenticated, authSession?.userId, loadProfile, roleCheckNonce])

  useEffect(() => {
    if (!authSession?.isAuthenticated || !profile?.profile_complete) return
    const timer = window.setTimeout(() => {
      if (route === 'dashboard') {
        void loadGrievances('all')
      } else if (route === 'my_grievances' || route === 'citizen_map') {
        void loadGrievances(grievanceFilter)
      } else if (
        route === 'grievance_detail' &&
        selectedRef &&
        !detailLoading &&
        !detailError &&
        detail?.tracking_ref !== selectedRef &&
        detail?.id !== selectedRef
      ) {
        void loadDetail(selectedRef)
      }
      if (
        (route === 'new_grievance' ||
          route === 'profile' ||
          route === 'my_grievances' ||
          route === 'citizen_map') &&
        (categories.length === 0 || jurisdictions.length === 0)
      ) {
        void loadCatalogs()
      }
    }, 0)
    return () => window.clearTimeout(timer)
  }, [
    authSession?.isAuthenticated,
    categories.length,
    detail?.id,
    detail?.tracking_ref,
    detailError,
    detailLoading,
    grievanceFilter,
    jurisdictions.length,
    loadCatalogs,
    loadDetail,
    loadGrievances,
    profile?.profile_complete,
    route,
    selectedRef,
  ])

  const handleSignOut = async () => {
    setSignOutError(null)
    const res = await signOutCitizenSession()
    if (!res.ok) {
      setSignOutError(
        res.error?.message || 'Sign-out failed on this browser session. Please retry.',
      )
      return
    }
    activeUserIdRef.current = null
    setAuthSession(null)
    setAuthCallbackError(null)
    resetAuthenticatedData()
    resetOnSignOut()
  }

  const handleOpenDetail = (refOrId: string, submittedNow = false) => {
    setSelectedRef(refOrId)
    setJustSubmittedRef(submittedNow ? refOrId : null)
    navigateTo('grievance_detail', refOrId)
    void loadDetail(refOrId)
  }

  if (roleError && authSession?.isAuthenticated) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--ls-canvas)] p-6">
        <section
          role="alert"
          className="w-full max-w-md space-y-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-state-warning-border)] bg-[var(--ls-surface)] p-6 text-center shadow-xs"
        >
          <h1 className="text-lg font-semibold text-[var(--ls-ink)]">
            Unable to Verify Account Access
          </h1>
          <p className="text-sm text-[var(--ls-muted)]">{roleError}</p>
          <div className="flex justify-center gap-3">
            <button
              type="button"
              onClick={() => {
                setRoleError(null)
                setRoleCheckNonce((prev) => prev + 1)
              }}
              className="rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-4 py-2 text-sm font-medium text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)]"
            >
              {t('common.retry')}
            </button>
            <button
              type="button"
              onClick={() => void handleSignOut()}
              className="rounded-[var(--ls-radius-control)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] px-4 py-2 text-sm font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]"
            >
              {t('nav.signOut')}
            </button>
          </div>
        </section>
      </div>
    )
  }

  if (!authSession?.isAuthenticated) {
    if (isVerifyingCallback) {
      return (
        <div
          role="status"
          aria-live="polite"
          aria-label={t('nav.verifyingSignIn')}
          className="min-h-screen flex items-center justify-center bg-[#f5f6f8] px-4"
        >
          <div className="w-full max-w-md border border-[#e5e5e5] bg-white p-7 shadow-sm space-y-5 animate-pulse">
            <div className="mx-auto h-6 w-32 rounded bg-[#e5e5e5]" />
            <div className="mx-auto h-3 w-56 rounded bg-[#e5e5e5]" />
            <div className="h-10 w-full rounded bg-[#e5e5e5]" />
            <div className="h-10 w-full rounded bg-[#e5e5e5]" />
            <div className="h-10 w-full rounded bg-[#14213d]/20" />
          </div>
          <span className="sr-only">{t('nav.verifyingSignIn')}</span>
        </div>
      )
    }
    return (
      <>
        {authCallbackError && (
          <div
            role="alert"
            className="mx-auto mt-4 max-w-md border border-red-200 bg-red-50 px-4 py-2.5 text-xs font-medium text-red-700"
          >
            {authCallbackError.message}
          </div>
        )}
        <CitizenLoginPage key={`auth-${domResetEpoch}`} />
      </>
    )
  }

  if (profileLoading && !profile) {
    return (
      <PortalLayout
        key={`portal-loading-${domResetEpoch}`}
        activeRoute={route}
        userLabel={authSession?.email ?? null}
        showNavigation={true}
        onNavigate={navigateTo}
        onSignOut={() => void handleSignOut()}
      >
        <div
          role="status"
          aria-live="polite"
          aria-label={t('nav.loadingDashboard')}
          className="mx-auto max-w-[780px] space-y-6 py-4 motion-safe:animate-pulse"
        >
          <div className="space-y-3 text-center">
            <div className="mx-auto h-8 w-64 rounded bg-[var(--ls-hover)]" />
            <div className="mx-auto h-4 w-80 max-w-full rounded bg-[var(--ls-hover)]" />
          </div>
          <div className="h-32 rounded-2xl border border-[var(--ls-divider)] bg-white p-5" />
          <div className="rounded-xl border border-[var(--ls-divider)] bg-white p-5 space-y-3">
            <div className="h-5 w-40 rounded bg-[var(--ls-hover)]" />
            {[0, 1, 2].map((row) => (
              <div key={row} className="flex items-center justify-between gap-4 border-t border-[var(--ls-divider)] pt-3">
                <div className="h-4 w-48 rounded bg-[var(--ls-hover)]" />
                <div className="h-6 w-20 rounded-full bg-[var(--ls-selected)]" />
              </div>
            ))}
          </div>
          <span className="sr-only">{t('portal.loadingAccount')}</span>
        </div>
      </PortalLayout>
    )
  }

  if (profileError && !profile) {
    return (
      <PortalLayout
        key={`portal-error-${domResetEpoch}`}
        activeRoute={route}
        showNavigation={false}
        onNavigate={navigateTo}
        onSignOut={() => void handleSignOut()}
      >
        <div
          role="alert"
          className="space-y-4 rounded-xl border border-red-200 bg-red-50 p-6 text-sm text-red-900"
        >
          <p>{profileError}</p>
          <button
            type="button"
            onClick={() => void loadProfile()}
            className="rounded-md border border-red-300 bg-white px-3.5 py-1.5 text-xs font-medium text-red-900"
          >
            {t('common.retry')}
          </button>
        </div>
      </PortalLayout>
    )
  }

  if (!profile) {
    return null
  }

  if (!profile.profile_complete) {
    return (
      <PortalLayout
        key={`portal-setup-${domResetEpoch}`}
        activeRoute="profile"
        userLabel={authSession?.email ?? null}
        userId={authSession?.userId ?? null}
        showNavigation={false}
        onNavigate={navigateTo}
        onSignOut={() => void handleSignOut()}
        routeAnnouncement={routeAnnouncement}
        routeChangeCount={routeChangeCount}
      >
        <ProfileScreen
          profile={profile}
          jurisdictions={jurisdictions}
          isFirstTimeSetup={true}
          onSaved={(updated) => {
            setProfile(updated)
            applyProfilePreference(updated.preferred_language)
            navigateTo('dashboard')
          }}
        />
      </PortalLayout>
    )
  }

  const renderMain = () => {
    switch (route) {
      case 'dashboard':
        return (
          <DashboardScreen
            profile={profile}
            grievanceData={grievanceList}
            isLoading={listLoading}
            errorMessage={listError}
            onRetry={() => void loadGrievances('all')}
            onRaiseGrievance={() => {
              setJustSubmittedRef(null)
              setAutoResumeDraft(false)
              navigateTo('new_grievance')
            }}
            onResumeDraft={() => {
              setJustSubmittedRef(null)
              setAutoResumeDraft(true)
              navigateTo('new_grievance')
            }}
            onViewAll={() => {
              setGrievanceFilter('all')
              navigateTo('my_grievances')
            }}
            onOpenDetail={(refOrId) => handleOpenDetail(refOrId, false)}
            onNavigateRoute={navigateSpa}
          />
        )
      case 'new_grievance':
        return (
          <NewGrievanceScreen
            citizenUserId={profile.id}
            profile={profile}
            autoResumeDraft={autoResumeDraft}
            categories={categories}
            jurisdictions={jurisdictions}
            catalogLoading={catalogLoading}
            catalogError={catalogError}
            onRetryCatalog={() => void loadCatalogs()}
            onCreated={(created) => {
              setAutoResumeDraft(false)
              setDetail(created)
              setSelectedRef(created.tracking_ref)
              setJustSubmittedRef(created.tracking_ref)
              navigateTo('grievance_detail')
            }}
            onCancel={() => {
              setAutoResumeDraft(false)
              navigateTo('dashboard')
            }}
          />
        )
      case 'my_grievances':
        return (
          <MyGrievancesScreen
            data={grievanceList}
            categories={categories}
            activeFilter={grievanceFilter}
            viewMode="list"
            isLoading={listLoading}
            errorMessage={listError}
            onChangeFilter={(filter) => setGrievanceFilter(filter)}
            onChangeViewMode={(mode) => navigateTo(mode === 'map' ? 'citizen_map' : 'my_grievances')}
            onRetry={() => void loadGrievances(grievanceFilter)}
            onOpenDetail={(refOrId) => handleOpenDetail(refOrId, false)}
            onRaiseNew={() => {
              setJustSubmittedRef(null)
              setAutoResumeDraft(false)
              navigateTo('new_grievance')
            }}
          />
        )
      case 'grievance_detail':
        return (
          <GrievanceDetailScreen
            detail={detail}
            isLoading={detailLoading}
            errorMessage={detailError}
            justSubmitted={Boolean(justSubmittedRef && detail?.tracking_ref === justSubmittedRef)}
            showCommunication={true}
            showResolutionFeedback={true}
            onBack={() => {
              setJustSubmittedRef(null)
              navigateTo('my_grievances')
            }}
            onBackHome={() => {
              setJustSubmittedRef(null)
              navigateTo('dashboard')
            }}
            onAskSahayak={(trackingRef) => {
              if (typeof window !== 'undefined') {
                window.dispatchEvent(
                  new CustomEvent('loksuno:open-sahayak', {
                    detail: {
                      prompt: `Explain the current status and next steps for grievance ${trackingRef}`,
                    },
                  }),
                )
              }
            }}
            onRetry={() => {
              if (selectedRef) void loadDetail(selectedRef)
            }}
          />
        )
      case 'assistant':
        return (
          <div className="py-2 sm:py-4">
            <CitizenSupportCompanion
              variant="inline"
              userId={profile.id}
              initialLocale={profile.preferred_language}
              initialVoiceMode={routeVoiceMode}
              onOpenManualForm={() => navigateTo('new_grievance')}
              onNavigateRoute={navigateSpa}
            />
          </div>
        )
      case 'citizen_map':
        return (
          <MyGrievancesScreen
            data={grievanceList}
            categories={categories}
            activeFilter={grievanceFilter}
            viewMode="map"
            isLoading={listLoading}
            errorMessage={listError}
            onChangeFilter={(filter) => setGrievanceFilter(filter)}
            onChangeViewMode={(mode) => navigateTo(mode === 'map' ? 'citizen_map' : 'my_grievances')}
            onRetry={() => void loadGrievances(grievanceFilter)}
            onOpenDetail={(refOrId) => handleOpenDetail(refOrId, false)}
            onRaiseNew={() => {
              setJustSubmittedRef(null)
              setAutoResumeDraft(false)
              navigateTo('new_grievance')
            }}
          />
        )
      case 'profile':
        return (
          <ProfileScreen
            profile={profile}
            jurisdictions={jurisdictions}
            isFirstTimeSetup={false}
            onBack={() => navigateTo('dashboard')}
            onSaved={(updated) => {
              setProfile(updated)
              applyProfilePreference(updated.preferred_language)
            }}
          />
        )
    }
  }

  return (
    <PortalLayout
      key={`portal-${domResetEpoch}`}
      activeRoute={route}
      userLabel={authSession?.email ?? null}
      userId={profile?.id ?? authSession?.userId ?? null}
      showNavigation={true}
      routeAnnouncement={routeAnnouncement}
      routeChangeCount={routeChangeCount}
      onNavigate={(nextRoute) => {
        setJustSubmittedRef(null)
        setAutoResumeDraft(false)
        navigateTo(nextRoute)
      }}
      onSignOut={() => void handleSignOut()}
    >
      {signOutError ? (
        <div
          role="alert"
          className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-xs text-red-900"
        >
          <span>{signOutError}</span>
          <button
            type="button"
            onClick={() => void handleSignOut()}
            className="rounded border border-red-300 bg-white px-2.5 py-1 text-[11px] font-medium text-red-900 hover:bg-red-100"
          >
            {t('common.retry')}
          </button>
        </div>
      ) : null}
      {renderMain()}
    </PortalLayout>
  )
}

export function CitizenPortal() {
  const [isAuthenticated, setIsAuthenticated] = useState(false)
  const persistRef = useRef<((lang: LanguageCode) => Promise<void>) | null>(null)

  const handlePersistNativeLanguage = useCallback(async (nextLang: LanguageCode) => {
    if (persistRef.current) {
      await persistRef.current(nextLang)
    }
  }, [])

  return (
    <AccessibilityProvider>
      <LocaleProvider
        isAuthenticated={isAuthenticated}
        onPersistNativeLanguage={handlePersistNativeLanguage}
      >
        <CitizenPortalContent
          onAuthSessionChange={setIsAuthenticated}
          persistRef={persistRef}
        />
      </LocaleProvider>
    </AccessibilityProvider>
  )
}
