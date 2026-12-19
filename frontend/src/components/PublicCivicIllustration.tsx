import React from 'react'

export interface PublicCivicIllustrationProps {
  className?: string
  showCheckmarkBadge?: boolean
}

/**
 * Lightweight, accessible vector architectural illustration for Civic Modern public and auth surfaces.
 * Uses only semantic CSS tokens without external assets, raster bloat, or decorative blobs.
 */
export const PublicCivicIllustration: React.FC<PublicCivicIllustrationProps> = ({
  className = '',
  showCheckmarkBadge = true,
}) => (
  <svg
    viewBox="0 0 360 220"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    aria-hidden="true"
    focusable="false"
    className={`w-full max-w-[360px] select-none ${className}`.trim()}
  >
    {/* Soft circular civic halo backdrop */}
    <circle cx="180" cy="112" r="84" fill="var(--ls-selected)" fillOpacity="0.6" />

    {/* Left civic tree */}
    <path
      d="M52 178v-30"
      stroke="var(--ls-border-strong)"
      strokeWidth="2"
      strokeLinecap="round"
    />
    <path
      d="M52 152c-16 0-26-11-26-26 0-12 8-22 19-25 3-10 14-14 23-8 10 6 14 21 9 34-4 13-13 25-25 25Z"
      fill="var(--ls-selected)"
      stroke="var(--ls-brand)"
      strokeOpacity="0.45"
      strokeWidth="1.5"
    />

    {/* Right civic tree */}
    <path
      d="M310 178v-24"
      stroke="var(--ls-border-strong)"
      strokeWidth="2"
      strokeLinecap="round"
    />
    <path
      d="M310 156c-13 0-21-9-21-22 0-10 6-18 15-21 3-8 12-11 19-6 8 5 12 17 7 28-3 10-10 21-20 21Z"
      fill="var(--ls-selected)"
      stroke="var(--ls-brand)"
      strokeOpacity="0.45"
      strokeWidth="1.5"
    />

    {/* Main municipal hall left wing */}
    <path
      d="M78 178V106l31-24 31 24v72H78Z"
      fill="var(--ls-surface)"
      stroke="var(--ls-brand)"
      strokeWidth="2"
      strokeLinejoin="round"
    />
    <path
      d="M71 110l38-30 38 30"
      stroke="var(--ls-brand)"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
    <rect
      x="93"
      y="118"
      width="11"
      height="19"
      rx="5.5"
      fill="var(--ls-selected)"
      stroke="var(--ls-brand)"
      strokeWidth="1.5"
    />
    <rect
      x="114"
      y="118"
      width="11"
      height="19"
      rx="5.5"
      fill="var(--ls-selected)"
      stroke="var(--ls-brand)"
      strokeWidth="1.5"
    />

    {/* Main municipal hall right wing */}
    <path
      d="M220 178V106l31-24 31 24v72h-62Z"
      fill="var(--ls-surface)"
      stroke="var(--ls-brand)"
      strokeWidth="2"
      strokeLinejoin="round"
    />
    <path
      d="M213 110l38-30 38 30"
      stroke="var(--ls-brand)"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
    <rect
      x="235"
      y="118"
      width="11"
      height="19"
      rx="5.5"
      fill="var(--ls-selected)"
      stroke="var(--ls-brand)"
      strokeWidth="1.5"
    />
    <rect
      x="256"
      y="118"
      width="11"
      height="19"
      rx="5.5"
      fill="var(--ls-selected)"
      stroke="var(--ls-brand)"
      strokeWidth="1.5"
    />

    {/* Central hall */}
    <path
      d="M140 178V84l40-32 40 32v94h-80Z"
      fill="var(--ls-surface)"
      stroke="var(--ls-brand)"
      strokeWidth="2.2"
      strokeLinejoin="round"
    />
    <path
      d="M134 88l46-37 46 37H134Z"
      fill="var(--ls-selected)"
      stroke="var(--ls-brand)"
      strokeWidth="2"
      strokeLinejoin="round"
    />
    {/* Flag */}
    <path d="M180 51V22" stroke="var(--ls-brand)" strokeWidth="2" strokeLinecap="round" />
    <path
      d="M180 24h24v12h-24V24Z"
      fill="var(--ls-surface)"
      stroke="var(--ls-brand)"
      strokeWidth="1.8"
      strokeLinejoin="round"
    />

    {/* Central windows and portal entrance */}
    <rect
      x="153"
      y="99"
      width="12"
      height="22"
      rx="6"
      fill="var(--ls-selected)"
      stroke="var(--ls-brand)"
      strokeWidth="1.6"
    />
    <rect
      x="174"
      y="99"
      width="12"
      height="22"
      rx="6"
      fill="var(--ls-selected)"
      stroke="var(--ls-brand)"
      strokeWidth="1.6"
    />
    <rect
      x="195"
      y="99"
      width="12"
      height="22"
      rx="6"
      fill="var(--ls-selected)"
      stroke="var(--ls-brand)"
      strokeWidth="1.6"
    />
    <rect
      x="162"
      y="142"
      width="36"
      height="36"
      rx="2"
      fill="var(--ls-surface-subtle)"
      stroke="var(--ls-brand)"
      strokeWidth="1.8"
    />

    {/* Ground hairline */}
    <path
      d="M24 178h312"
      stroke="var(--ls-border-strong)"
      strokeWidth="2"
      strokeLinecap="round"
    />

    {/* Verification checkmark seal */}
    {showCheckmarkBadge ? (
      <g>
        <circle cx="242" cy="54" r="18" fill="var(--ls-brand)" />
        <path
          d="M234.5 54.5l5 5 10.5-10.5"
          stroke="var(--ls-on-brand)"
          strokeWidth="2.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </g>
    ) : null}
  </svg>
)
