import React, { useEffect, useRef, useState } from 'react'
import { AccessibilityDialog } from '../components/AccessibilityDialog'
import { EmergencyCallButton } from '../components/EmergencyCallButton'
import { LanguageSelector } from '../components/LanguageSelector'
import { LokSunoLogo } from '../components/LokSunoLogo'
import { getCitizenPortalIcon } from '../features/citizen-portal/citizenNav'
import { navigateSpa } from '../features/ai-support/tourEngine'
import { useMediaQuery } from '../hooks/useMediaQuery'
import { useLocale } from '../i18n/localeContextState'
import { getCanonicalPathForCitizenView } from '../routes/routeRegistry'
import { getStoredAvatar, subscribeAvatarUpdates } from '../services/avatarStorage'
import { getCurrentCitizenSession } from '../services/authService'
import type { PortalRoute } from '../types/citizen'

export type { PortalRoute }

export interface PortalLayoutProps {
  activeRoute: PortalRoute
  onNavigate?: (route: PortalRoute) => void
  onSignOut?: () => void
  userLabel?: string | null
  userId?: string | null
  showNavigation?: boolean
  routeAnnouncement?: string
  routeChangeCount?: number
  mainRef?: React.RefObject<HTMLElement | null>
  children: React.ReactNode
}

function getInitials(label?: string | null): string {
  if (!label) return 'LS'
  const cleaned = label.split('@')[0].trim()
  const parts = cleaned.split(/[\s._-]+/).filter(Boolean)
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase()
  }
  return cleaned.slice(0, 2).toUpperCase() || 'LS'
}

export const PortalLayout: React.FC<PortalLayoutProps> = ({
  activeRoute,
  onNavigate,
  onSignOut,
  userLabel: explicitUserLabel,
  userId: explicitUserId,
  showNavigation = true,
  routeAnnouncement = '',
  routeChangeCount = 0,
  mainRef,
  children,
}) => {
  const { t, isGoogleTranslated, googleTranslateUnavailable, preferenceError, clearPreferenceError } =
    useLocale()
  const isDesktop = useMediaQuery('(min-width: 1024px)', true)

  const [fetchedUserLabel, setFetchedUserLabel] = useState<string | null>(null)
  const [fetchedUserId, setFetchedUserId] = useState<string | null>(null)
  const effectiveUserId = explicitUserId !== undefined ? explicitUserId : fetchedUserId
  const [userMenuOpen, setUserMenuOpen] = useState(false)
  const [avatarUrl, setAvatarUrl] = useState<string | null>(() => getStoredAvatar(effectiveUserId))
  const userMenuRef = useRef<HTMLDivElement | null>(null)
  const internalMainRef = useRef<HTMLElement | null>(null)
  const resolvedMainRef = mainRef ?? internalMainRef
  const userLabel = explicitUserLabel !== undefined ? explicitUserLabel : fetchedUserLabel

  const handleNavigate = (nextRoute: PortalRoute) => {
    if (onNavigate) {
      onNavigate(nextRoute)
      return
    }
    navigateSpa(getCanonicalPathForCitizenView(nextRoute))
  }

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setAvatarUrl(getStoredAvatar(effectiveUserId))
    }, 0)
    const unsub = subscribeAvatarUpdates(setAvatarUrl, effectiveUserId)
    return () => {
      window.clearTimeout(timer)
      unsub()
    }
  }, [effectiveUserId])

  useEffect(() => {
    if (explicitUserLabel !== undefined && explicitUserId !== undefined) return
    let active = true
    void getCurrentCitizenSession().then((session) => {
      if (!active) return
      if (explicitUserLabel === undefined) {
        setFetchedUserLabel(session?.email ?? null)
      }
      if (explicitUserId === undefined) {
        setFetchedUserId(session?.userId ?? null)
      }
    })
    return () => {
      active = false
    }
  }, [explicitUserLabel, explicitUserId])

  useEffect(() => {
    if (routeChangeCount > 0 && resolvedMainRef.current) {
      resolvedMainRef.current.focus()
    }
  }, [routeChangeCount, resolvedMainRef])

  useEffect(() => {
    if (!userMenuOpen) return
    const handleOutsideClick = (e: MouseEvent) => {
      if (userMenuRef.current && !userMenuRef.current.contains(e.target as Node)) {
        setUserMenuOpen(false)
      }
    }
    const handleEscape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setUserMenuOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutsideClick)
    document.addEventListener('keydown', handleEscape)
    return () => {
      document.removeEventListener('mousedown', handleOutsideClick)
      document.removeEventListener('keydown', handleEscape)
    }
  }, [userMenuOpen])

  const primaryNavItems: Array<{ id: PortalRoute; supportId: string; label: string; iconKey: 'dashboard' | 'new_grievance' | 'my_grievances'; active: boolean }> =
    showNavigation
      ? [
          {
            id: 'dashboard',
            supportId: 'dashboard',
            label: t('nav.dashboard'),
            iconKey: 'dashboard',
            active: activeRoute === 'dashboard',
          },
          {
            id: 'new_grievance',
            supportId: 'new_grievance',
            label: t('nav.newGrievance'),
            iconKey: 'new_grievance',
            active: activeRoute === 'new_grievance',
          },
          {
            id: 'my_grievances',
            supportId: 'my_grievances',
            label: t('nav.myGrievances'),
            iconKey: 'my_grievances',
            active: activeRoute === 'my_grievances' || activeRoute === 'grievance_detail',
          },
        ]
      : []

  return (
    <div className="flex min-h-screen flex-col bg-[var(--ls-canvas)] text-[var(--ls-ink)]">
      {/* Citizen Civic Modern Horizontal Top Header */}
      <header className="sticky top-0 z-30 shrink-0 border-b border-[var(--ls-divider)] bg-[var(--ls-surface)]">
        <div className="mx-auto flex min-h-14 w-full max-w-[1440px] flex-wrap items-center justify-between gap-2 px-3 py-2 sm:px-6 lg:px-8">
          <div className="flex min-w-0 items-center gap-4 lg:gap-6">
            <a
              href="/portal"
              onClick={(e) => {
                if (
                  showNavigation &&
                  !e.metaKey &&
                  !e.ctrlKey &&
                  !e.shiftKey &&
                  !e.altKey &&
                  e.button === 0
                ) {
                  e.preventDefault()
                  handleNavigate('dashboard')
                }
              }}
              className="shrink-0 focus:outline-none"
            >
              <LokSunoLogo />
            </a>

            {showNavigation && isDesktop ? (
              <nav aria-label={t('nav.ariaLabel')} className="flex items-center gap-1">
                {primaryNavItems.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    data-support-target={`citizen.nav.${item.supportId}`}
                    aria-current={item.active ? 'page' : undefined}
                    onClick={() => handleNavigate(item.id)}
                    className={`inline-flex items-center gap-2 rounded-[var(--ls-radius-control)] px-3 py-1.5 text-sm transition-colors duration-[var(--ls-duration-hover)] ${
                      item.active
                        ? 'bg-[var(--ls-selected)] font-semibold text-[var(--ls-brand)]'
                        : 'font-medium text-[var(--ls-ink-secondary)] hover:bg-[var(--ls-hover)] hover:text-[var(--ls-ink)]'
                    }`}
                  >
                    <span className="shrink-0 [&>svg]:h-4 [&>svg]:w-4">
                      {getCitizenPortalIcon(item.iconKey)}
                    </span>
                    <span>{item.label}</span>
                  </button>
                ))}
              </nav>
            ) : null}
          </div>

          <div className="flex min-w-0 flex-wrap items-center justify-end gap-1.5 sm:gap-2.5">
            <div className="hidden sm:block">
              <EmergencyCallButton size="sm" variant="outline" />
            </div>
            <LanguageSelector compact />
            <AccessibilityDialog />

            {(userLabel || showNavigation || onSignOut) && (
              <div ref={userMenuRef} className="relative">
                <button
                  type="button"
                  data-support-target="citizen.account.menu"
                  onClick={() => setUserMenuOpen((prev) => !prev)}
                  aria-haspopup="menu"
                  aria-expanded={userMenuOpen}
                  aria-label={t('common.userMenuAria')}
                  className="inline-flex h-9 items-center gap-2 rounded-[var(--ls-radius-control)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] px-2.5 text-sm font-medium text-[var(--ls-ink)] transition-colors duration-[var(--ls-duration-hover)] hover:bg-[var(--ls-hover)]"
                >
                  <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center overflow-hidden rounded-full bg-[var(--ls-brand)] text-[11px] font-semibold text-[var(--ls-on-brand)]">
                    {avatarUrl ? (
                      <img src={avatarUrl} alt="" className="h-full w-full object-cover" />
                    ) : (
                      getInitials(userLabel)
                    )}
                  </span>
                  <span className="hidden sm:inline">{t('common.userLabel')}</span>
                  <svg
                    viewBox="0 0 20 20"
                    className="h-4 w-4 text-[var(--ls-muted)]"
                    fill="currentColor"
                    aria-hidden="true"
                  >
                    <path
                      fillRule="evenodd"
                      d="M5.23 7.21a.75.75 0 0 1 1.06.02L10 11.168l3.71-3.938a.75.75 0 1 1 1.08 1.04l-4.25 4.5a.75.75 0 0 1-1.08 0l-4.25-4.5a.75.75 0 0 1 .02-1.06Z"
                      clipRule="evenodd"
                    />
                  </svg>
                </button>

                {userMenuOpen ? (
                  <div
                    role="menu"
                    aria-label={t('common.userOptionsAria')}
                    style={{ boxShadow: 'var(--ls-shadow-popover)' }}
                    className="absolute right-0 z-50 mt-2 w-56 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] py-1.5 text-[var(--ls-ink)]"
                  >
                    {userLabel ? (
                      <div className="border-b border-[var(--ls-divider)] px-3.5 py-2">
                        <p className="text-[11px] font-medium text-[var(--ls-muted)]">
                          {'Signed in as'}
                        </p>
                        <p className="truncate text-xs font-semibold text-[var(--ls-ink)]">
                          {userLabel}
                        </p>
                      </div>
                    ) : null}

                    {showNavigation ? (
                      <>
                        <button
                          type="button"
                          role="menuitem"
                          data-support-target="citizen.nav.profile"
                          onClick={() => {
                            setUserMenuOpen(false)
                            handleNavigate('profile')
                          }}
                          className="flex w-full items-center gap-2.5 px-3.5 py-2 text-left text-sm text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]"
                        >
                          <span className="shrink-0">{getCitizenPortalIcon('profile')}</span>
                          <span>{t('nav.profile')}</span>
                        </button>
                        <a
                          href="/portal/settings"
                          role="menuitem"
                          data-support-target="citizen.nav.settings"
                          onClick={(e) => {
                            setUserMenuOpen(false)
                            if (
                              !e.metaKey &&
                              !e.ctrlKey &&
                              !e.shiftKey &&
                              !e.altKey &&
                              e.button === 0
                            ) {
                              e.preventDefault()
                              navigateSpa('/portal/settings')
                            }
                          }}
                          className="flex items-center gap-2.5 px-3.5 py-2 text-sm text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]"
                        >
                          <span className="shrink-0">{getCitizenPortalIcon('settings')}</span>
                          <span>{'Settings'}</span>
                        </a>
                        <a
                          href="/portal/assistant"
                          role="menuitem"
                          data-support-target="citizen.nav.assistant"
                          onClick={(e) => {
                            setUserMenuOpen(false)
                            if (
                              !e.metaKey &&
                              !e.ctrlKey &&
                              !e.shiftKey &&
                              !e.altKey &&
                              e.button === 0
                            ) {
                              e.preventDefault()
                              navigateSpa('/portal/assistant')
                            }
                          }}
                          className="flex items-center gap-2.5 px-3.5 py-2 text-sm text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]"
                        >
                          <span className="shrink-0">{getCitizenPortalIcon('assistant')}</span>
                          <span>{'AI Assistant'}</span>
                        </a>
                        <a
                          href="/portal/grievances?view=map"
                          role="menuitem"
                          data-support-target="citizen.nav.citizen_map"
                          onClick={(e) => {
                            setUserMenuOpen(false)
                            if (
                              !e.metaKey &&
                              !e.ctrlKey &&
                              !e.shiftKey &&
                              !e.altKey &&
                              e.button === 0
                            ) {
                              e.preventDefault()
                              navigateSpa('/portal/grievances?view=map')
                            }
                          }}
                          className="flex items-center gap-2.5 px-3.5 py-2 text-sm text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]"
                        >
                          <span className="shrink-0">{getCitizenPortalIcon('citizen_map')}</span>
                          <span>{'Map View'}</span>
                        </a>
                        <a
                          href="/help"
                          role="menuitem"
                          onClick={() => setUserMenuOpen(false)}
                          className="flex items-center gap-2.5 px-3.5 py-2 text-sm text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]"
                        >
                          <span>{'Help & Support'}</span>
                        </a>
                      </>
                    ) : null}

                    {onSignOut ? (
                      <div className={showNavigation ? 'mt-1 border-t border-[var(--ls-divider)] pt-1' : ''}>
                        <button
                          type="button"
                          role="menuitem"
                          onClick={() => {
                            setUserMenuOpen(false)
                            onSignOut()
                          }}
                          className="flex w-full items-center gap-2.5 px-3.5 py-2 text-left text-sm font-medium text-[var(--ls-danger)] hover:bg-red-50"
                        >
                          <span>{t('nav.signOut')}</span>
                        </button>
                      </div>
                    ) : null}
                  </div>
                ) : null}
              </div>
            )}
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main
        ref={resolvedMainRef}
        id="main-content"
        tabIndex={-1}
        className={`ls-workspace-pattern-bg min-w-0 flex-1 px-4 py-5 focus:outline-none sm:px-6 lg:px-8 ${
          showNavigation && !isDesktop ? 'pb-28' : 'pb-24'
        }`}
      >
        <div className="mx-auto w-full max-w-[1440px] min-w-0 space-y-5">
          <a
            href="#main-content"
            className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded focus:bg-[var(--ls-brand-800)] focus:px-3 focus:py-2 focus:text-xs focus:font-medium focus:text-white"
          >
            {t('nav.skipToContent')}
          </a>

          <p role="status" aria-live="polite" className="sr-only">
            {routeAnnouncement}
          </p>

          {preferenceError ? (
            <div
              role="alert"
              className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-red-300 bg-[#FDECEC] px-4 py-2.5 text-xs text-red-900"
            >
              <span>{preferenceError}</span>
              <button
                type="button"
                onClick={clearPreferenceError}
                className="rounded border border-red-300 bg-white px-2.5 py-1 text-xs font-medium text-red-900 hover:bg-red-100"
              >
                {t('common.cancel')}
              </button>
            </div>
          ) : null}

          {isGoogleTranslated ? (
            <p
              role="status"
              aria-live="polite"
              className="rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface)] px-3.5 py-2 text-xs text-[var(--ls-muted)]"
            >
              {googleTranslateUnavailable
                ? t('languageSelector.googleTranslateUnavailable')
                : t('languageSelector.googleTranslateActive')}
            </p>
          ) : null}

          {children}
        </div>
      </main>

      {/* Mobile Bottom Navigation (renders INSTEAD of desktop nav below 768px) */}
      {showNavigation && !isDesktop ? (
        <nav
          aria-label={t('nav.ariaLabel')}
          className="fixed inset-x-0 bottom-0 z-30 flex items-center justify-around border-t border-[var(--ls-divider)] bg-[var(--ls-surface)] px-1 py-1.5 shadow-sm"
        >
          {primaryNavItems.map((item) => (
            <button
              key={item.id}
              type="button"
              data-support-target={`citizen.nav.${item.supportId}`}
              aria-current={item.active ? 'page' : undefined}
              onClick={() => handleNavigate(item.id)}
              className={`flex min-h-11 min-w-0 flex-1 flex-col items-center justify-center gap-0.5 rounded-[var(--ls-radius-control)] px-2 py-1 text-[11px] transition-colors ${
                item.active
                  ? 'font-semibold text-[var(--ls-brand)]'
                  : 'font-medium text-[var(--ls-ink-secondary)] hover:bg-[var(--ls-hover)]'
              }`}
            >
              <span className="shrink-0 [&>svg]:h-5 [&>svg]:w-5">
                {getCitizenPortalIcon(item.iconKey)}
              </span>
              <span className="max-w-full truncate">{item.label}</span>
            </button>
          ))}
        </nav>
      ) : null}
    </div>
  )
}
