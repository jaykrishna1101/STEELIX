import React from 'react'

export interface LokSunoLogoProps {
  compact?: boolean
  inverted?: boolean
  subtitle?: string
  showDivider?: boolean
}

export const LokSunoLogo: React.FC<LokSunoLogoProps> = ({
  compact = false,
  inverted = false,
  subtitle,
  showDivider = true,
}) => {
  return (
    <div className="inline-flex min-w-0 items-center gap-3">
      <span
        translate="no"
        className={`notranslate ls-serif block shrink-0 text-xl font-semibold leading-none tracking-tight sm:text-2xl ${
          inverted ? 'text-white' : 'text-[var(--ls-brand)]'
        }`}
      >
        LokSuno
      </span>
      {!compact && (
        <div
          className={`hidden min-w-0 sm:block ${
            showDivider
              ? `border-l pl-3 ${
                  inverted ? 'border-white/30' : 'border-[var(--ls-divider)]'
                }`
              : ''
          }`}
        >
          <span
            className={`block truncate text-xs font-medium leading-tight ${
              inverted ? 'text-white' : 'text-[var(--ls-ink)]'
            }`}
          >
            {subtitle ?? 'Citizen Grievance Redressal'}
          </span>
          <span
            className={`block truncate text-[11px] leading-tight ${
              inverted ? 'text-white/75' : 'text-[var(--ls-muted)]'
            }`}
          >
            Nagpur Municipal Corporation
          </span>
        </div>
      )}
    </div>
  )
}
