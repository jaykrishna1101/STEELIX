import React from 'react'
import { SpinnerIcon } from '../Icons'

export type ButtonVariant = 'primary' | 'secondary' | 'outline' | 'ghost' | 'danger'
export type ButtonSize = 'sm' | 'md' | 'lg'

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant
  size?: ButtonSize
  loading?: boolean
  loadingText?: string
  fullWidth?: boolean
  leadingIcon?: React.ReactNode
  trailingIcon?: React.ReactNode
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    'border border-transparent bg-[var(--ls-brand)] text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)]',
  secondary:
    'border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]',
  outline:
    'border border-[var(--ls-border-strong)] bg-transparent text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]',
  ghost:
    'border border-transparent bg-transparent text-[var(--ls-ink-secondary)] hover:bg-[var(--ls-hover)] hover:text-[var(--ls-ink)]',
  danger:
    'border border-[var(--ls-state-danger-border)] bg-[var(--ls-state-danger-fg)] text-white hover:opacity-90',
}

const SIZE_CLASSES: Record<ButtonSize, string> = {
  sm: 'min-h-8 gap-1.5 px-2.5 py-1 text-xs font-medium rounded-[var(--ls-radius-control)]',
  md: 'min-h-9 gap-2 px-3.5 py-1.5 text-sm font-medium rounded-[var(--ls-radius-control)]',
  lg: 'min-h-11 gap-2 px-4 py-2.5 text-base font-medium rounded-[var(--ls-radius-control)]',
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  (
    {
      variant = 'secondary',
      size = 'md',
      loading = false,
      loadingText,
      fullWidth = false,
      leadingIcon,
      trailingIcon,
      disabled,
      type = 'button',
      className = '',
      children,
      ...props
    },
    ref,
  ) => {
    const isDisabled = Boolean(disabled || loading)
    return (
      <button
        ref={ref}
        type={type}
        disabled={isDisabled}
        aria-busy={loading || undefined}
        className={`inline-flex items-center justify-center whitespace-nowrap transition-colors duration-[var(--ls-duration-hover)] ease-[var(--ls-ease-standard)] disabled:cursor-not-allowed disabled:opacity-55 ${VARIANT_CLASSES[variant]} ${SIZE_CLASSES[size]} ${
          fullWidth ? 'w-full' : ''
        } ${className}`}
        {...props}
      >
        {loading ? (
          <SpinnerIcon className="h-4 w-4 shrink-0" />
        ) : leadingIcon ? (
          <span className="inline-flex shrink-0 items-center">{leadingIcon}</span>
        ) : null}
        <span>{loading && loadingText ? loadingText : children}</span>
        {!loading && trailingIcon ? (
          <span className="inline-flex shrink-0 items-center">{trailingIcon}</span>
        ) : null}
      </button>
    )
  },
)

Button.displayName = 'Button'

export interface IconButtonProps
  extends Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, 'children'> {
  label: string
  tooltip?: string
  icon: React.ReactNode
  variant?: ButtonVariant
  size?: ButtonSize
  loading?: boolean
}

const ICON_SIZE_CLASSES: Record<ButtonSize, string> = {
  sm: 'h-8 w-8 rounded-[var(--ls-radius-control)]',
  md: 'h-9 w-9 rounded-[var(--ls-radius-control)]',
  lg: 'h-11 w-11 rounded-[var(--ls-radius-control)]',
}

export const IconButton = React.forwardRef<HTMLButtonElement, IconButtonProps>(
  (
    {
      label,
      tooltip,
      icon,
      variant = 'ghost',
      size = 'md',
      loading = false,
      disabled,
      type = 'button',
      className = '',
      ...props
    },
    ref,
  ) => {
    const isDisabled = Boolean(disabled || loading)
    return (
      <button
        ref={ref}
        type={type}
        disabled={isDisabled}
        aria-label={label}
        title={tooltip ?? label}
        aria-busy={loading || undefined}
        className={`inline-flex shrink-0 items-center justify-center transition-colors duration-[var(--ls-duration-hover)] ease-[var(--ls-ease-standard)] disabled:cursor-not-allowed disabled:opacity-55 ${VARIANT_CLASSES[variant]} ${ICON_SIZE_CLASSES[size]} ${className}`}
        {...props}
      >
        {loading ? <SpinnerIcon className="h-4 w-4" /> : icon}
      </button>
    )
  },
)

IconButton.displayName = 'IconButton'
