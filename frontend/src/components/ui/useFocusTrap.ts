import { useEffect, useRef, type RefObject } from 'react'

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])'

export interface UseFocusTrapOptions {
  open: boolean
  containerRef: RefObject<HTMLElement | null>
  onEscape: () => void
  initialFocusRef?: RefObject<HTMLElement | null>
  returnFocusRef?: RefObject<HTMLElement | null>
  returnFocusOnClose?: boolean
}

export function useFocusTrap({
  open,
  containerRef,
  onEscape,
  initialFocusRef,
  returnFocusRef,
  returnFocusOnClose = true,
}: UseFocusTrapOptions): void {
  const previousActiveRef = useRef<HTMLElement | null>(null)
  const onEscapeRef = useRef(onEscape)

  useEffect(() => {
    onEscapeRef.current = onEscape
  }, [onEscape])

  useEffect(() => {
    if (!open || typeof document === 'undefined') return

    previousActiveRef.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null
    const capturedReturnTarget = returnFocusRef?.current ?? null

    const focusTimer = window.setTimeout(() => {
      if (initialFocusRef?.current) {
        initialFocusRef.current.focus()
        return
      }
      const container = containerRef.current
      if (!container) return
      const focusable = Array.from(container.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR))
      if (focusable.length > 0) {
        focusable[0].focus()
      } else {
        container.focus()
      }
    }, 0)

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        onEscapeRef.current()
        return
      }
      if (event.key !== 'Tab' || !containerRef.current) return
      const focusable = Array.from(
        containerRef.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR),
      )
      if (focusable.length === 0) {
        event.preventDefault()
        return
      }
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first.focus()
      }
    }

    document.addEventListener('keydown', onKeyDown)
    return () => {
      window.clearTimeout(focusTimer)
      document.removeEventListener('keydown', onKeyDown)
      if (returnFocusOnClose) {
        const restoreEl = capturedReturnTarget ?? previousActiveRef.current
        if (restoreEl) {
          window.setTimeout(() => {
            if (restoreEl.isConnected) {
              restoreEl.focus()
            }
          }, 0)
        }
      }
    }
  }, [open, containerRef, initialFocusRef, returnFocusRef, returnFocusOnClose])
}
