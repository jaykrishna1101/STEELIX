import React from 'react'

const IconWrap: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <svg
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth={1.5}
    strokeLinecap="round"
    strokeLinejoin="round"
    className="h-[18px] w-[18px] shrink-0"
    aria-hidden="true"
    focusable="false"
  >
    {children}
  </svg>
)

export const NavIconHome = () => (
  <IconWrap>
    <path d="M3 10.5L12 3l9 7.5" />
    <path d="M5 9.5V20h5v-6h4v6h5V9.5" />
  </IconWrap>
)

export const NavIconPlusSquare = () => (
  <IconWrap>
    <rect x="3" y="3" width="18" height="18" rx="2" />
    <path d="M12 8v8M8 12h8" />
  </IconWrap>
)

export const NavIconList = () => (
  <IconWrap>
    <path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01" />
  </IconWrap>
)

export const NavIconUser = () => (
  <IconWrap>
    <circle cx="12" cy="8" r="4" />
    <path d="M4 20c0-3.5 3.6-6 8-6s8 2.5 8 6" />
  </IconWrap>
)

export const NavIconAssistant = () => (
  <IconWrap>
    <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
    <path d="M8 9h8M8 13h5" />
  </IconWrap>
)

export const NavIconMapPin = () => (
  <IconWrap>
    <path d="M12 21s-6-5.7-6-11a6 6 0 1 1 12 0c0 5.3-6 11-6 11z" />
    <circle cx="12" cy="10" r="2.5" />
  </IconWrap>
)

export const NavIconSettings = () => (
  <IconWrap>
    <circle cx="12" cy="12" r="3" />
    <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 0 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 0 1-4 0v-.2a1.7 1.7 0 0 0-1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 0 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 0 1 0-4h.2a1.7 1.7 0 0 0 1.5-1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 0 1 4 0v.2a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9c.2.6.8 1 1.5 1H21a2 2 0 0 1 0 4h-.2a1.7 1.7 0 0 0-1.4 1z" />
  </IconWrap>
)

export const NavIconInbox = () => (
  <IconWrap>
    <polyline points="22 12 16 12 14 15 10 15 8 12 2 12" />
    <path d="M5.5 5.1 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.5-6.9A2 2 0 0 0 16.7 4H7.3a2 2 0 0 0-1.8 1.1z" />
  </IconWrap>
)

export const NavIconPriority = () => (
  <IconWrap>
    <circle cx="12" cy="12" r="9" />
    <path d="M12 7v5l3 2" />
  </IconWrap>
)

export const NavIconWorkload = () => (
  <IconWrap>
    <path d="M18 20V10M12 20V4M6 20v-6" />
  </IconWrap>
)

export const NavIconCalendar = () => (
  <IconWrap>
    <rect x="3" y="4" width="18" height="18" rx="2" />
    <path d="M16 2v4M8 2v4M3 10h18" />
  </IconWrap>
)

export const NavIconPerformance = () => (
  <IconWrap>
    <path d="M3 3v18h18" />
    <rect x="7" y="10" width="3" height="7" />
    <rect x="12" y="6" width="3" height="11" />
    <rect x="17" y="13" width="3" height="4" />
  </IconWrap>
)

export const NavIconPivot = () => (
  <IconWrap>
    <rect x="3" y="3" width="18" height="18" rx="2" />
    <path d="M3 9h18M9 21V9" />
  </IconWrap>
)

export const NavIconScorecard = () => (
  <IconWrap>
    <circle cx="12" cy="9" r="6" />
    <path d="M8.5 14.5 7 22l5-3 5 3-1.5-7.5" />
  </IconWrap>
)

export const NavIconTrends = () => (
  <IconWrap>
    <polyline points="22 7 13.5 15.5 8.5 10.5 2 17" />
    <polyline points="16 7 22 7 22 13" />
  </IconWrap>
)

export const NavIconEdit = () => (
  <IconWrap>
    <path d="M12 20h9" />
    <path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z" />
  </IconWrap>
)

export const NavIconAudit = () => (
  <IconWrap>
    <rect x="4" y="3" width="16" height="18" rx="2" />
    <path d="M8 8h8M8 12h8M8 16h5" />
  </IconWrap>
)

export const NavIconUsers = () => (
  <IconWrap>
    <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
    <circle cx="9" cy="7" r="4" />
    <path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75" />
  </IconWrap>
)

export const NavIconBuilding = () => (
  <IconWrap>
    <rect x="4" y="2" width="16" height="20" rx="2" />
    <path d="M9 22v-4h6v4" />
    <path d="M8 6h.01M12 6h.01M16 6h.01M8 10h.01M12 10h.01M16 10h.01M8 14h.01M12 14h.01M16 14h.01" />
  </IconWrap>
)

export const NavIconActivity = () => (
  <IconWrap>
    <polyline points="22 12 18 12 15 21 9 3 6 12 2 12" />
  </IconWrap>
)

export const NavIconShieldCheck = () => (
  <IconWrap>
    <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
    <path d="m9 12 2 2 4-4" />
  </IconWrap>
)
