import { getOfficerNavItems } from './officerNav'

interface OfficerSkeletonProps {
  label?: string
}

interface OfficerShellSkeletonProps extends OfficerSkeletonProps {
  activePath?: string
}

export function OfficerContentSkeleton({ label = 'Loading...' }: OfficerSkeletonProps) {
  return (
    <div
      role="status"
      aria-live="polite"
      aria-label={label}
      className="motion-safe:animate-pulse space-y-6"
    >
      <div className="space-y-3 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-6">
        <div className="h-3 w-28 rounded bg-[var(--ls-hover)]" />
        <div className="h-6 w-56 rounded bg-[var(--ls-hover)]" />
      </div>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <div
            key={i}
            className="h-28 space-y-3 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-5"
          >
            <div className="h-3 w-24 rounded bg-[var(--ls-hover)]" />
            <div className="h-7 w-16 rounded bg-[var(--ls-selected)]" />
          </div>
        ))}
      </div>
      <div className="h-64 space-y-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-6">
        <div className="h-5 w-48 rounded bg-[var(--ls-hover)]" />
        <div className="h-4 w-full rounded bg-[var(--ls-hover)]" />
        <div className="h-4 w-5/6 rounded bg-[var(--ls-hover)]" />
        <div className="h-4 w-2/3 rounded bg-[var(--ls-hover)]" />
      </div>
      <span className="sr-only">{label}</span>
    </div>
  )
}

export function OfficerShellSkeleton({
  label = 'Loading...',
  activePath,
}: OfficerShellSkeletonProps) {
  const currentPath =
    activePath ?? (typeof window !== 'undefined' ? window.location.pathname : '/officer')
  const navItems = getOfficerNavItems(currentPath)

  return (
    <div className="min-h-screen bg-[var(--ls-canvas)] text-[var(--ls-ink)]">
      <header className="relative z-30 border-b border-[var(--ls-divider)] bg-[var(--ls-surface)]">
        <div className="flex min-h-14 items-center justify-between px-4 py-2 sm:px-6">
          <span className="ls-serif text-xl font-semibold text-[var(--ls-brand)]">LokSuno</span>
        </div>
      </header>
      <div className="flex min-h-[calc(100vh-3.6rem)]">
        <aside className="hidden w-60 shrink-0 border-r border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] px-3 py-4 lg:block">
          <div className="space-y-4">
            <div className="border-b border-[var(--ls-divider)] px-2 pb-2.5">
              <p className="text-xs font-semibold text-[var(--ls-ink)]">
                OFFICER WORKSPACE
              </p>
              <p className="mt-0.5 text-[11px] text-[var(--ls-muted)]">
                Nagpur Municipal Corporation
              </p>
            </div>
            <nav className="space-y-1 text-sm font-medium">
              {navItems.map((item) => (
                <div
                  key={item.id}
                  className={`rounded-[var(--ls-radius-control)] border-l-[3px] px-3 py-2 ${
                    item.active
                      ? 'border-[var(--ls-brand)] bg-[var(--ls-selected)] font-semibold text-[var(--ls-ink)]'
                      : 'border-transparent text-[var(--ls-ink-secondary)]'
                  }`}
                >
                  {item.label}
                </div>
              ))}
            </nav>
          </div>
        </aside>
        <main className="ls-workspace-pattern-bg min-w-0 flex-1 px-4 py-5 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-[1360px]">
            <OfficerContentSkeleton label={label} />
          </div>
        </main>
      </div>
    </div>
  )
}
