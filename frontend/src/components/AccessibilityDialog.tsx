import React, { useCallback, useId, useRef, useState } from 'react'
import { useLocale } from '../i18n/localeContextState'
import { AccessibilitySettingsPanel } from './AccessibilitySettingsPanel'
import { useFocusTrap } from './ui/useFocusTrap'

export const AccessibilityDialog: React.FC = () => {
  const { t } = useLocale()
  const [isOpen, setIsOpen] = useState(false)
  const triggerRef = useRef<HTMLButtonElement | null>(null)
  const dialogRef = useRef<HTMLDivElement | null>(null)
  const closeBtnRef = useRef<HTMLButtonElement | null>(null)

  const titleId = useId()
  const descId = useId()
  const dialogId = useId()

  const closeDialog = useCallback(() => {
    setIsOpen(false)
  }, [])

  useFocusTrap({
    open: isOpen,
    containerRef: dialogRef,
    onEscape: closeDialog,
    initialFocusRef: closeBtnRef,
    returnFocusRef: triggerRef,
    returnFocusOnClose: true,
  })

  return (
    <div className="relative inline-block">
      <button
        ref={triggerRef}
        type="button"
        aria-haspopup="dialog"
        aria-expanded={isOpen}
        aria-controls={dialogId}
        aria-label={t('accessibility.triggerAriaLabel')}
        onClick={() => setIsOpen((prev) => !prev)}
        className="whitespace-nowrap rounded-[var(--ls-radius-control)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] px-2.5 py-1.5 text-xs font-medium text-[var(--ls-ink)] transition-colors duration-[var(--ls-duration-hover)] hover:bg-[var(--ls-hover)]"
      >
        {t('accessibility.triggerLabel')}
      </button>

      {isOpen ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget) {
              closeDialog()
            }
          }}
        >
          <div
            ref={dialogRef}
            id={dialogId}
            role="dialog"
            aria-modal="true"
            aria-labelledby={titleId}
            aria-describedby={descId}
            tabIndex={-1}
            style={{ boxShadow: 'var(--ls-shadow-dialog)' }}
            className="max-h-[90dvh] w-full max-w-md overflow-y-auto rounded-[var(--ls-radius-dialog)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-6 text-[var(--ls-ink)] focus:outline-none"
          >
            <div className="flex items-start justify-between gap-3 border-b border-[var(--ls-divider)] pb-3">
              <div>
                <h2 id={titleId} className="text-base font-semibold text-[var(--ls-ink)]">
                  {t('accessibility.dialogTitle')}
                </h2>
                <p id={descId} className="mt-1 text-xs leading-relaxed text-[var(--ls-muted)]">
                  {t('accessibility.dialogDescription')}
                </p>
              </div>
              <button
                ref={closeBtnRef}
                type="button"
                onClick={closeDialog}
                className="rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-2.5 py-1 text-xs font-medium text-[var(--ls-ink)] transition-colors duration-[var(--ls-duration-hover)] hover:bg-[var(--ls-hover)]"
              >
                {t('common.close')}
              </button>
            </div>

            <div className="mt-4">
              <AccessibilitySettingsPanel idPrefix="dialog-a11y" />
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}
