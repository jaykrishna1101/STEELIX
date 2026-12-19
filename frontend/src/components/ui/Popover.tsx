import React, { useCallback, useEffect, useId, useRef, useState } from 'react'

export interface PopoverProps {
  trigger: (props: {
    'aria-expanded': boolean
    'aria-haspopup': 'dialog'
    'aria-controls': string
    onClick: () => void
  }) => React.ReactNode
  align?: 'left' | 'right'
  panelClassName?: string
  ariaLabel: string
  children: (helpers: { close: () => void }) => React.ReactNode
}

export const Popover: React.FC<PopoverProps> = ({
  trigger,
  align = 'left',
  panelClassName = '',
  ariaLabel,
  children,
}) => {
  const [open, setOpen] = useState(false)
  const panelId = useId()
  const rootRef = useRef<HTMLDivElement | null>(null)
  const restoreFocusRef = useRef(true)

  const closeFromUser = useCallback(() => {
    setOpen(false)
  }, [])

  useEffect(() => {
    if (!open) return
    restoreFocusRef.current = true
    const container = rootRef.current

    const handlePointerDown = (event: MouseEvent) => {
      if (container && !container.contains(event.target as Node)) {
        restoreFocusRef.current = false
        setOpen(false)
      }
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        restoreFocusRef.current = true
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', handlePointerDown)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('mousedown', handlePointerDown)
      document.removeEventListener('keydown', handleKeyDown)
      if (restoreFocusRef.current) {
        const triggerEl = container?.querySelector<HTMLElement>(`[aria-controls="${panelId}"]`)
        window.setTimeout(() => triggerEl?.focus(), 0)
      }
    }
  }, [open, panelId])

  return (
    <div ref={rootRef} className="relative inline-block">
      {trigger({
        'aria-expanded': open,
        'aria-haspopup': 'dialog',
        'aria-controls': panelId,
        onClick: () => setOpen((prev) => !prev),
      })}
      {open && (
        <div
          id={panelId}
          role="dialog"
          aria-label={ariaLabel}
          style={{ boxShadow: 'var(--ls-shadow-popover)' }}
          className={`absolute top-full z-40 mt-1.5 min-w-56 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-2 text-[var(--ls-ink)] transition-opacity duration-[var(--ls-duration-menu)] ease-[var(--ls-ease-standard)] ${
            align === 'right' ? 'right-0' : 'left-0'
          } ${panelClassName}`}
        >
          {children({ close: closeFromUser })}
        </div>
      )}
    </div>
  )
}

export interface ActionMenuItem {
  id: string
  label: string
  onSelect: () => void
  disabled?: boolean
  destructive?: boolean
  icon?: React.ReactNode
}

export interface ActionMenuProps {
  triggerLabel: string
  menuLabel: string
  items: ActionMenuItem[]
  align?: 'left' | 'right'
  renderTrigger?: (props: {
    'aria-haspopup': 'menu'
    'aria-expanded': boolean
    'aria-controls': string
    onClick: () => void
    onKeyDown: (event: React.KeyboardEvent<HTMLButtonElement>) => void
  }) => React.ReactNode
}

export const ActionMenu: React.FC<ActionMenuProps> = ({
  triggerLabel,
  menuLabel,
  items,
  align = 'right',
  renderTrigger,
}) => {
  const [open, setOpen] = useState(false)
  const menuId = useId()
  const rootRef = useRef<HTMLDivElement | null>(null)
  const menuRef = useRef<HTMLDivElement | null>(null)

  const focusItemAtIndex = useCallback((index: number) => {
    const enabled = Array.from(
      menuRef.current?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]:not([disabled])') ?? [],
    )
    if (enabled.length === 0) return
    const bounded = ((index % enabled.length) + enabled.length) % enabled.length
    enabled[bounded]?.focus()
  }, [])

  const closeMenu = useCallback(
    (restoreFocus = true) => {
      setOpen(false)
      if (restoreFocus) {
        window.setTimeout(() => {
          const triggerEl = rootRef.current?.querySelector<HTMLElement>(`[aria-controls="${menuId}"]`)
          triggerEl?.focus()
        }, 0)
      }
    },
    [menuId],
  )

  useEffect(() => {
    if (!open) return
    const focusTimer = window.setTimeout(() => {
      focusItemAtIndex(0)
    }, 0)
    const handleOutside = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        closeMenu(false)
      }
    }
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        closeMenu(true)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    document.addEventListener('keydown', handleKey)
    return () => {
      window.clearTimeout(focusTimer)
      document.removeEventListener('mousedown', handleOutside)
      document.removeEventListener('keydown', handleKey)
    }
  }, [open, focusItemAtIndex, closeMenu])

  const handleTriggerKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>) => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      setOpen(true)
    }
  }

  const handleMenuKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    const enabled = Array.from(
      menuRef.current?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]:not([disabled])') ?? [],
    )
    if (enabled.length === 0) return
    const currentIdx = enabled.indexOf(document.activeElement as HTMLButtonElement)
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      focusItemAtIndex(currentIdx + 1)
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      focusItemAtIndex(currentIdx <= 0 ? enabled.length - 1 : currentIdx - 1)
    } else if (event.key === 'Home') {
      event.preventDefault()
      focusItemAtIndex(0)
    } else if (event.key === 'End') {
      event.preventDefault()
      focusItemAtIndex(enabled.length - 1)
    } else if (event.key === 'Tab') {
      closeMenu(false)
    }
  }

  return (
    <div ref={rootRef} className="relative inline-block">
      {renderTrigger ? (
        renderTrigger({
          'aria-haspopup': 'menu',
          'aria-expanded': open,
          'aria-controls': menuId,
          onClick: () => setOpen((prev) => !prev),
          onKeyDown: handleTriggerKeyDown,
        })
      ) : (
        <button
          type="button"
          aria-haspopup="menu"
          aria-expanded={open}
          aria-controls={menuId}
          onClick={() => setOpen((prev) => !prev)}
          onKeyDown={handleTriggerKeyDown}
          className="inline-flex min-h-9 items-center gap-1.5 rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-3 py-1.5 text-sm font-medium text-[var(--ls-ink)] transition-colors duration-[var(--ls-duration-hover)] hover:bg-[var(--ls-hover)]"
        >
          {triggerLabel}
        </button>
      )}

      {open && (
        <div
          ref={menuRef}
          id={menuId}
          role="menu"
          aria-label={menuLabel}
          onKeyDown={handleMenuKeyDown}
          style={{ boxShadow: 'var(--ls-shadow-popover)' }}
          className={`absolute top-full z-40 mt-1.5 min-w-48 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] py-1 text-[var(--ls-ink)] ${
            align === 'right' ? 'right-0' : 'left-0'
          }`}
        >
          {items.map((item) => (
            <button
              key={item.id}
              type="button"
              role="menuitem"
              disabled={item.disabled}
              onClick={() => {
                closeMenu(true)
                item.onSelect()
              }}
              className={`flex w-full items-center gap-2 px-3 py-2 text-left text-sm transition-colors duration-[var(--ls-duration-hover)] disabled:cursor-not-allowed disabled:opacity-50 ${
                item.destructive
                  ? 'text-[var(--ls-state-danger-fg)] hover:bg-[var(--ls-state-danger-bg)] focus:bg-[var(--ls-state-danger-bg)]'
                  : 'text-[var(--ls-ink)] hover:bg-[var(--ls-hover)] focus:bg-[var(--ls-hover)]'
              }`}
            >
              {item.icon ? <span className="shrink-0">{item.icon}</span> : null}
              <span className="truncate">{item.label}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

export interface TooltipProps {
  content: string
  children: (triggerProps: {
    'aria-describedby'?: string
    onMouseEnter: () => void
    onMouseLeave: () => void
    onFocus: () => void
    onBlur: () => void
    onKeyDown: (event: React.KeyboardEvent) => void
  }) => React.ReactNode
}

export const Tooltip: React.FC<TooltipProps> = ({ content, children }) => {
  const [visible, setVisible] = useState(false)
  const tooltipId = useId()

  return (
    <span className="relative inline-flex">
      {children({
        'aria-describedby': visible ? tooltipId : undefined,
        onMouseEnter: () => setVisible(true),
        onMouseLeave: () => setVisible(false),
        onFocus: () => setVisible(true),
        onBlur: () => setVisible(false),
        onKeyDown: (event) => {
          if (event.key === 'Escape' && visible) {
            setVisible(false)
          }
        },
      })}
      {visible && (
        <span
          id={tooltipId}
          role="tooltip"
          style={{ boxShadow: 'var(--ls-shadow-popover)' }}
          className="pointer-events-none absolute bottom-full left-1/2 z-50 mb-1.5 -translate-x-1/2 whitespace-nowrap rounded-[var(--ls-radius-control)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] px-2.5 py-1 text-xs font-medium text-[var(--ls-ink)]"
        >
          {content}
        </span>
      )}
    </span>
  )
}
