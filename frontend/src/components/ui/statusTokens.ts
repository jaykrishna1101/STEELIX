export type BadgeTone = 'neutral' | 'info' | 'success' | 'warning' | 'danger'

export const STATUS_TONE_STYLES: Record<BadgeTone, string> = {
  neutral:
    'border-[var(--ls-state-neutral-border)] bg-[var(--ls-state-neutral-bg)] text-[var(--ls-state-neutral-fg)]',
  info: 'border-[var(--ls-state-info-border)] bg-[var(--ls-state-info-bg)] text-[var(--ls-state-info-fg)]',
  success:
    'border-[var(--ls-state-success-border)] bg-[var(--ls-state-success-bg)] text-[var(--ls-state-success-fg)]',
  warning:
    'border-[var(--ls-state-warning-border)] bg-[var(--ls-state-warning-bg)] text-[var(--ls-state-warning-fg)]',
  danger:
    'border-[var(--ls-state-danger-border)] bg-[var(--ls-state-danger-bg)] text-[var(--ls-state-danger-fg)]',
}
