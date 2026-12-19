import React from 'react'

interface MiniBotLauncherProps {
  isOpen: boolean
  onClick: () => void
}

/**
 * Minimal contextual Sahayak help trigger adhering to Civic Modern craft guidelines.
 * Replaces the legacy 3D floating mascot without blocking navigation or primary actions.
 */
export const MiniBotLauncher: React.FC<MiniBotLauncherProps> = ({ isOpen, onClick }) => {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={isOpen ? 'Close LokSuno Support Assistant' : 'Open LokSuno Support Assistant'}
      title={isOpen ? 'Minimise Sahayak' : 'Ask Sahayak'}
      className="inline-flex h-9 items-center gap-1.5 rounded-full border border-[#D4E2E7] bg-white px-3.5 text-xs font-semibold text-[#24586D] shadow-sm transition-colors hover:border-[#24586D] hover:bg-[#F2F7F9] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#24586D]"
    >
      <svg
        viewBox="0 0 20 20"
        className="h-3.5 w-3.5 shrink-0"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.75"
        aria-hidden="true"
      >
        <path
          d="M10 3a6.5 6.5 0 0 1 6.5 6.5v3a2.5 2.5 0 0 1-2.5 2.5H11l-2.5 2.5L6 15H6a2.5 2.5 0 0 1-2.5-2.5v-3A6.5 6.5 0 0 1 10 3Z"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      <span>{isOpen ? 'Close Sahayak' : 'Ask Sahayak'}</span>
    </button>
  )
}
