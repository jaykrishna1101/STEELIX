import React from 'react'
import { AlertCircleIcon, AlertTriangleIcon, CheckIcon, InfoIcon } from '../Icons'
import { STATUS_TONE_STYLES, type BadgeTone } from './statusTokens'

export type { BadgeTone }

export interface StatusBadgeProps {
  tone?: BadgeTone
  label: string
  icon?: React.ReactNode
  size?: 'sm' | 'md'
  className?: string
}

function renderDefaultToneIcon(tone: BadgeTone): React.ReactNode {
  switch (tone) {
    case 'success':
      return <CheckIcon className="h-3.5 w-3.5 shrink-0" />
    case 'warning':
      return <AlertTriangleIcon className="h-3.5 w-3.5 shrink-0" />
    case 'danger':
      return <AlertCircleIcon className="h-3.5 w-3.5 shrink-0" />
    case 'info':
      return <InfoIcon className="h-3.5 w-3.5 shrink-0" />
    default:
      return (
        <svg viewBox="0 0 12 12" className="h-2.5 w-2.5 shrink-0" fill="currentColor" aria-hidden="true">
          <circle cx="6" cy="6" r="3" />
        </svg>
      )
  }
}

export const StatusBadge: React.FC<StatusBadgeProps> = ({
  tone = 'neutral',
  label,
  icon,
  size = 'sm',
  className = '',
}) => (
  <span
    data-status-tone={tone}
    className={`loksuno-status-pill inline-flex items-center gap-1.5 rounded-[var(--ls-radius-full)] border font-medium leading-none ${
      size === 'md' ? 'px-3 py-1 text-xs' : 'px-2 py-0.5 text-xs'
    } ${STATUS_TONE_STYLES[tone]} ${className}`}
  >
    {icon ?? renderDefaultToneIcon(tone)}
    <span>{label}</span>
  </span>
)
