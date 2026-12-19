import React from 'react'

export interface StateCardAction {
  label: string
  onClick?: () => void
  href?: string
  variant?: 'primary' | 'secondary'
}

const PRIMARY_ACTION_CLS =
  'inline-flex min-h-9 items-center justify-center rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-4 py-2 text-sm font-medium text-[var(--ls-on-brand)] transition-colors duration-[var(--ls-duration-hover)] hover:bg-[var(--ls-brand-hover)]'

const SECONDARY_ACTION_CLS =
  'inline-flex min-h-9 items-center justify-center rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-4 py-2 text-sm font-medium text-[var(--ls-ink)] transition-colors duration-[var(--ls-duration-hover)] hover:bg-[var(--ls-hover)]'

const renderAction = (action: StateCardAction, isPrimary: boolean) => {
  const cls = isPrimary ? PRIMARY_ACTION_CLS : SECONDARY_ACTION_CLS
  if (action.href) {
    return (
      <a href={action.href} className={cls}>
        {action.label}
      </a>
    )
  }
  return (
    <button type="button" onClick={action.onClick} className={cls}>
      {action.label}
    </button>
  )
}

export const LoadingStateCard: React.FC<{
  title?: string
  description?: string
}> = ({
  title = 'Loading information',
  description = 'Please wait while LokSuno loads the latest records.',
}) => (
  <div
    role="status"
    aria-live="polite"
    aria-label={title}
    className="space-y-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-6 sm:p-8"
  >
    <div className="motion-safe:animate-pulse space-y-3">
      <div className="h-4 w-40 rounded bg-[var(--ls-hover)]" />
      <div className="space-y-2.5">
        <div className="h-3.5 w-full rounded bg-[var(--ls-hover)]" />
        <div className="h-3.5 w-5/6 rounded bg-[var(--ls-hover)]" />
        <div className="h-3.5 w-2/3 rounded bg-[var(--ls-selected)]" />
      </div>
    </div>
    <span className="sr-only">{title}</span>
    <span className="sr-only">{description}</span>
  </div>
)

export const EmptyStateCard: React.FC<{
  title: string
  description: string
  primaryAction?: StateCardAction
  secondaryAction?: StateCardAction
}> = ({ title, description, primaryAction, secondaryAction }) => (
  <div className="rounded-[var(--ls-radius-panel)] border border-dashed border-[var(--ls-border-strong)] bg-[var(--ls-surface)] p-8 text-center">
    <h2 className="text-base font-semibold text-[var(--ls-ink)]">{title}</h2>
    <p className="mx-auto mt-1.5 max-w-md text-sm leading-relaxed text-[var(--ls-muted)]">
      {description}
    </p>
    {(primaryAction || secondaryAction) && (
      <div className="mt-5 flex flex-wrap justify-center gap-2.5">
        {primaryAction ? renderAction(primaryAction, true) : null}
        {secondaryAction ? renderAction(secondaryAction, false) : null}
      </div>
    )}
  </div>
)

export const UnavailableStateCard: React.FC<{
  title: string
  description: string
  badgeLabel?: string
  primaryAction?: StateCardAction
  secondaryAction?: StateCardAction
}> = ({
  title,
  description,
  badgeLabel = 'Unavailable',
  primaryAction,
  secondaryAction,
}) => (
  <div
    role="status"
    className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-6 text-center sm:p-8"
  >
    <span className="inline-flex rounded-[var(--ls-radius-full)] border border-[var(--ls-state-neutral-border)] bg-[var(--ls-state-neutral-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--ls-state-neutral-fg)]">
      {badgeLabel}
    </span>
    <h2 className="mt-3 text-base font-semibold text-[var(--ls-ink)]">{title}</h2>
    <p className="mx-auto mt-1.5 max-w-md text-sm leading-relaxed text-[var(--ls-muted)]">
      {description}
    </p>
    {(primaryAction || secondaryAction) && (
      <div className="mt-5 flex flex-wrap justify-center gap-2.5">
        {primaryAction ? renderAction(primaryAction, true) : null}
        {secondaryAction ? renderAction(secondaryAction, false) : null}
      </div>
    )}
  </div>
)

export type SystemErrorCode = 401 | 403 | 404 | 429 | 500 | 503 | 'offline'

const ERROR_DEFAULTS: Record<SystemErrorCode, { title: string; description: string }> = {
  401: {
    title: 'Session expired (401)',
    description: 'Your session has expired or you are not signed in. Please sign in again to continue.',
  },
  403: {
    title: 'Access denied (403)',
    description: 'You do not have permission to view this section or perform this action.',
  },
  404: {
    title: 'Page or record not found (404)',
    description: 'The requested page or grievance reference could not be found.',
  },
  429: {
    title: 'Too many requests (429)',
    description: 'Please wait a moment before trying again.',
  },
  500: {
    title: 'Unexpected server error (500)',
    description: 'Something went wrong while processing your request. Your unsaved input has not been discarded.',
  },
  503: {
    title: 'Service temporarily unavailable (503)',
    description: 'This service is currently unavailable. Standard grievance registration remains available.',
  },
  offline: {
    title: 'You are currently offline',
    description: 'Network connectivity is unavailable. Local drafts remain saved on this device until you reconnect.',
  },
}

export const ErrorStateCard: React.FC<{
  code: SystemErrorCode
  title?: string
  description?: string
  primaryAction?: StateCardAction
  secondaryAction?: StateCardAction
}> = ({ code, title, description, primaryAction, secondaryAction }) => {
  const defaults = ERROR_DEFAULTS[code]
  const codeBadge = code === 'offline' ? 'Offline' : `HTTP ${code}`
  return (
    <div
      role="alert"
      className="mx-auto max-w-lg rounded-[var(--ls-radius-panel)] border border-[var(--ls-state-danger-border)] bg-[var(--ls-surface)] p-6 text-center sm:p-8"
    >
      <span className="inline-flex rounded-[var(--ls-radius-full)] border border-[var(--ls-state-danger-border)] bg-[var(--ls-state-danger-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--ls-state-danger-fg)] ls-tabular">
        {codeBadge}
      </span>
      <h1 className="mt-3 text-lg font-semibold text-[var(--ls-ink)]">
        {title ?? defaults.title}
      </h1>
      <p className="mt-1.5 text-sm leading-relaxed text-[var(--ls-muted)]">
        {description ?? defaults.description}
      </p>
      {(primaryAction || secondaryAction) && (
        <div className="mt-5 flex flex-wrap justify-center gap-2.5">
          {primaryAction ? renderAction(primaryAction, true) : null}
          {secondaryAction ? renderAction(secondaryAction, false) : null}
        </div>
      )}
    </div>
  )
}

const SUPPORT_CARD_TITLE = 'Human Support & Callback'
const SUPPORT_CARD_BODY =
  'Live human-support agent queuing is not yet connected in this environment. You can submit your grievance directly using the standard guided form, or call 112 for emergencies.'
const SUPPORT_CARD_CTA = 'Open Standard Grievance Form'

export const HumanSupportQueueCard: React.FC<{
  onUseStandardForm?: () => void
}> = ({ onUseStandardForm }) => (
  <div className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-5 text-sm text-[var(--ls-ink)]">
    <p className="font-semibold text-[var(--ls-ink)]">{SUPPORT_CARD_TITLE}</p>
    <p className="mt-1 text-xs leading-relaxed text-[var(--ls-muted)]">{SUPPORT_CARD_BODY}</p>
    {onUseStandardForm && (
      <button
        type="button"
        onClick={onUseStandardForm}
        className="mt-3 inline-flex min-h-8 items-center rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-3.5 py-1.5 text-xs font-medium text-[var(--ls-on-brand)] transition-colors duration-[var(--ls-duration-hover)] hover:bg-[var(--ls-brand-hover)]"
      >
        {SUPPORT_CARD_CTA}
      </button>
    )}
  </div>
)
