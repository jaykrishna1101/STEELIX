import React, { useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { AccessibilityDialog } from '../components/AccessibilityDialog'
import { EmergencyCallButton } from '../components/EmergencyCallButton'
import { LanguageSelector } from '../components/LanguageSelector'
import { LokSunoLogo } from '../components/LokSunoLogo'
import { useFocusTrap } from '../components/ui/useFocusTrap'
import { useLocale } from '../i18n/localeContextState'

export interface PublicLayoutProps {
  activePath?: string
  variant?: 'public' | 'auth'
  showAuthActions?: boolean
  showFooterArtwork?: boolean
  children: React.ReactNode
}

const PUBLIC_NAV = [
  { href: '/services', label: 'Services' },
  { href: '/track', label: 'Track' },
  { href: '/help', label: 'Help' },
]

export const PublicLayout: React.FC<PublicLayoutProps> = ({
  activePath = '/',
  variant = 'public',
  showAuthActions = true,
  children,
}) => {
  const { t } = useLocale()
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const mobileDrawerRef = useRef<HTMLDivElement | null>(null)
  const closeButtonRef = useRef<HTMLButtonElement | null>(null)

  const isAuthVariant = variant === 'auth'

  useFocusTrap({
    open: mobileMenuOpen && !isAuthVariant,
    containerRef: mobileDrawerRef,
    onEscape: () => setMobileMenuOpen(false),
    initialFocusRef: closeButtonRef,
    returnFocusOnClose: true,
  })

  return (
    <div className="min-h-screen flex flex-col bg-[var(--ls-canvas)] text-[var(--ls-ink)]">
      {/* Single Horizontal Header */}
      <header className="sticky top-0 z-30 border-b border-[var(--ls-divider)] bg-[var(--ls-surface)]">
        <div className="mx-auto flex min-h-16 max-w-[1440px] flex-wrap items-center justify-between gap-2 px-3 py-2 sm:px-6 lg:px-8">
          <div className="flex min-w-0 items-center gap-2.5 sm:gap-4">
            {!isAuthVariant ? (
              <button
                type="button"
                onClick={() => setMobileMenuOpen((prev) => !prev)}
                aria-expanded={mobileMenuOpen}
                aria-label={t('publicNav.toggle')}
                className="inline-flex h-10 w-10 items-center justify-center rounded-[var(--ls-radius-control)] border border-[var(--ls-divider)] text-[var(--ls-ink)] hover:bg-[var(--ls-hover)] md:hidden"
              >
                <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth={2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M4 6h16M4 12h16M4 18h16" />
                </svg>
              </button>
            ) : null}
            <a href="/" aria-label={t('publicNav.homeAria')} className="shrink-0 focus:outline-none">
              <LokSunoLogo compact />
            </a>

            {!isAuthVariant ? (
              <nav aria-label={t('publicNav.primaryAria')} className="hidden items-center gap-1 md:flex">
                {PUBLIC_NAV.map((item) => {
                  const isActive = activePath.startsWith(item.href)
                  return (
                    <a
                      key={item.href}
                      href={item.href}
                      aria-current={isActive ? 'page' : undefined}
                      className={`rounded-[var(--ls-radius-control)] px-3 py-1.5 text-sm transition-colors ${
                        isActive
                          ? 'bg-[var(--ls-selected)] font-semibold text-[var(--ls-brand)]'
                          : 'font-medium text-[var(--ls-ink-secondary)] hover:bg-[var(--ls-hover)] hover:text-[var(--ls-ink)]'
                      }`}
                    >
                      {item.label}
                    </a>
                  )
                })}
              </nav>
            ) : null}
          </div>

          <div className="flex items-center gap-2 sm:gap-3">
            <LanguageSelector compact />
            <AccessibilityDialog />
            {isAuthVariant ? (
              <a
                href="/"
                className="hidden rounded-[var(--ls-radius-control)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] px-3 py-1.5 text-xs font-medium text-[var(--ls-ink-secondary)] hover:bg-[var(--ls-hover)] hover:text-[var(--ls-ink)] sm:inline-flex"
              >
                Public website
              </a>
            ) : null}
            {!isAuthVariant && showAuthActions ? (
              <div className="hidden items-center gap-2 sm:flex">
                <a
                  href="/login"
                  className="rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-3.5 py-2 text-xs font-semibold text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)]"
                >
                  Sign in
                </a>
              </div>
            ) : null}
          </div>
        </div>

        {/* Accessible Mobile Menu Drawer (portaled to escape header z-30 stacking context) */}
        {mobileMenuOpen && !isAuthVariant && typeof document !== 'undefined'
          ? createPortal(
              <div
                className="fixed inset-0 z-[9990] flex md:hidden"
                role="dialog"
                aria-modal="true"
                aria-label={t('publicNav.mobileAria')}
              >
                <div
                  className="fixed inset-0 bg-black/45"
                  onClick={() => setMobileMenuOpen(false)}
                  aria-hidden="true"
                />
                <div
                  ref={mobileDrawerRef}
                  className="relative z-[9995] flex w-72 max-w-[85vw] flex-col justify-between border-r border-[var(--ls-divider)] bg-[var(--ls-surface)] px-4 py-5 shadow-xl"
                >
                  <div className="space-y-4">
                    <div className="flex items-center justify-between border-b border-[var(--ls-divider)] pb-3">
                      <LokSunoLogo compact />
                      <button
                        ref={closeButtonRef}
                        type="button"
                        onClick={() => setMobileMenuOpen(false)}
                        className="rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-2.5 py-1 text-xs font-medium text-[var(--ls-ink)]"
                      >
                        {'Close'}
                      </button>
                    </div>
                    <nav aria-label={t('publicNav.mobileAria')} className="space-y-1">
                      {[{ href: '/', label: 'Home' }, ...PUBLIC_NAV].map((item) => {
                        const isActive =
                          item.href === '/'
                            ? activePath === '/'
                            : activePath.startsWith(item.href)
                        return (
                          <a
                            key={item.href}
                            href={item.href}
                            aria-current={isActive ? 'page' : undefined}
                            onClick={() => setMobileMenuOpen(false)}
                            className={`block rounded-[var(--ls-radius-control)] px-3 py-2 text-sm font-semibold ${
                              isActive
                                ? 'bg-[var(--ls-selected)] text-[var(--ls-brand)]'
                                : 'text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]'
                            }`}
                          >
                            {item.label}
                          </a>
                        )
                      })}
                    </nav>
                  </div>
                  <div className="space-y-2 border-t border-[var(--ls-divider)] pt-4">
                    {showAuthActions ? (
                      <div className="flex gap-2">
                        <a
                          href="/login"
                          onClick={() => setMobileMenuOpen(false)}
                          className="flex-1 rounded-[var(--ls-radius-control)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] px-3 py-2 text-center text-xs font-semibold text-[var(--ls-ink)]"
                        >
                          {'Sign in'}
                        </a>
                        <a
                          href="/register"
                          onClick={() => setMobileMenuOpen(false)}
                          className="flex-1 rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-3 py-2 text-center text-xs font-semibold text-[var(--ls-on-brand)]"
                        >
                          {'Create account'}
                        </a>
                      </div>
                    ) : null}
                    <EmergencyCallButton size="sm" fullWidth />
                  </div>
                </div>
              </div>,
              document.body,
            )
          : null}
      </header>

      <main id="main-content" tabIndex={-1} className="flex flex-1 flex-col focus:outline-none">
        {children}
      </main>

      <footer className="border-t border-[var(--ls-divider)] bg-[var(--ls-surface)] text-[var(--ls-ink)]">
        <div
          className={`mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-4 px-4 py-4 text-xs text-[var(--ls-muted)] sm:px-6 lg:px-8 ${
            isAuthVariant ? '' : 'pb-16 sm:pb-4 lg:pr-44'
          }`}
        >
          <nav aria-label={t('publicNav.footerAria')} className="flex flex-wrap items-center gap-4 sm:gap-6">
            <a href="/policies/privacy" className="hover:text-[var(--ls-ink)] hover:underline">
              Privacy
            </a>
            <a href="/policies/terms" className="hover:text-[var(--ls-ink)] hover:underline">
              Terms of use
            </a>
            <a href="/accessibility" className="hover:text-[var(--ls-ink)] hover:underline">
              Accessibility
            </a>
            <a href="/help" className="hover:text-[var(--ls-ink)] hover:underline">
              Help
            </a>
            <a href="/admin/login" className="hover:text-[var(--ls-ink)] hover:underline">
              Admin sign-in
            </a>
          </nav>
          <div className="flex flex-wrap items-center gap-3">
            <a href="tel:112" className="font-medium text-red-700 hover:underline">
              Emergency 112
            </a>
            <span aria-hidden="true">·</span>
            <span>{t('publicNav.footerBrand')}</span>
          </div>
        </div>
      </footer>
    </div>
  )
}
