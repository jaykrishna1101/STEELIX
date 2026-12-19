import React, { useId, useRef } from 'react'
import { CloseIcon } from '../Icons'
import { IconButton } from './Button'
import { useFocusTrap } from './useFocusTrap'

export type DrawerSize = 'sm' | 'md' | 'lg' | 'xl'

export interface DrawerProps {
  open: boolean
  onClose: () => void
  title: string
  description?: string
  side?: 'left' | 'right'
  size?: DrawerSize
  closeLabel?: string
  footer?: React.ReactNode
  children: React.ReactNode
}

const WIDTH_CLASSES: Record<DrawerSize, string> = {
  sm: 'sm:max-w-sm',
  md: 'sm:max-w-md',
  lg: 'sm:max-w-xl',
  xl: 'sm:max-w-2xl',
}

export const Drawer: React.FC<DrawerProps> = ({
  open,
  onClose,
  title,
  description,
  side = 'right',
  size = 'lg',
  closeLabel = 'Close panel',
  footer,
  children,
}) => {
  const drawerId = useId()
  const titleId = `${drawerId}-title`
  const descId = `${drawerId}-desc`
  const panelRef = useRef<HTMLDivElement | null>(null)

  useFocusTrap({
    open,
    containerRef: panelRef,
    onEscape: onClose,
    returnFocusOnClose: true,
  })

  if (!open) return null

  return (
    <div
      className={`fixed inset-0 z-50 flex bg-black/45 ${
        side === 'left' ? 'justify-start' : 'justify-end'
      }`}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          onClose()
        }
      }}
    >
      <div
        ref={panelRef}
        id={drawerId}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descId : undefined}
        tabIndex={-1}
        style={{ boxShadow: 'var(--ls-shadow-dialog)' }}
        className={`flex h-full w-full flex-col bg-[var(--ls-surface)] text-[var(--ls-ink)] transition-transform duration-[var(--ls-duration-panel)] ease-[var(--ls-ease-standard)] focus:outline-none ${
          side === 'left'
            ? 'border-r border-[var(--ls-divider)]'
            : 'border-l border-[var(--ls-divider)]'
        } ${WIDTH_CLASSES[size]}`}
      >
        <div className="flex items-start justify-between gap-3 border-b border-[var(--ls-divider)] px-5 py-4">
          <div className="min-w-0">
            <h2 id={titleId} className="text-base font-semibold leading-snug text-[var(--ls-ink)]">
              {title}
            </h2>
            {description && (
              <p id={descId} className="mt-1 text-xs leading-relaxed text-[var(--ls-muted)]">
                {description}
              </p>
            )}
          </div>
          <IconButton
            label={closeLabel}
            icon={<CloseIcon className="h-4 w-4" />}
            size="sm"
            onClick={onClose}
          />
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>

        {footer && (
          <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] px-5 py-3">
            {footer}
          </div>
        )}
      </div>
    </div>
  )
}
