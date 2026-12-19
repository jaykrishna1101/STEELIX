/// <reference types="node" />
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { useState } from 'react'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AccessibilityProvider } from '../../accessibility/AccessibilityContext'
import { useAccessibility } from '../../accessibility/accessibilityContextState'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { ThemeProvider } from '../../theme/ThemeContext'
import { THEME_STORAGE_KEY, useTheme } from '../../theme/themeContextState'
import { AccessibilityDialog } from '../AccessibilityDialog'
import { PlusSquareIconFallback } from './testHelpers'
import { StatusPill } from '../StatusPill'
import { EmptyStateCard, ErrorStateCard, LoadingStateCard, UnavailableStateCard } from '../SystemStates'
import {
  ActionMenu,
  Button,
  ConfirmDialog,
  ContextualSelector,
  DataTable,
  Drawer,
  FormField,
  IconButton,
  InlineNotice,
  Input,
  ModalDialog,
  PageContainer,
  Popover,
  SearchInput,
  SearchableSelect,
  SplitWorkspace,
  StatusBadge,
  ToastRegion,
  Toolbar,
  Tooltip,
} from './index'

function ThemeHarness() {
  const { theme, preference, setPreference, setPortalSurface } = useTheme()
  const { setReducedMotion, effectiveReducedMotion } = useAccessibility()
  return (
    <div>
      <span data-testid="theme-state">{`${theme}:${preference}:${effectiveReducedMotion}`}</span>
      <button type="button" onClick={() => setPortalSurface('citizen')}>
        Use Citizen Surface
      </button>
      <button type="button" onClick={() => setPreference('graphite')}>
        Enable Graphite
      </button>
      <button type="button" onClick={() => setReducedMotion('reduce')}>
        Force Reduced Motion
      </button>
    </div>
  )
}

function InteractiveOverlayHarness() {
  const [modalOpen, setModalOpen] = useState(false)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [confirmedReason, setConfirmedReason] = useState('')
  const [menuChoice, setMenuChoice] = useState('')

  return (
    <div>
      <button type="button" onClick={() => setModalOpen(true)}>
        Open Dialog Trigger
      </button>
      <button type="button" onClick={() => setConfirmOpen(true)}>
        Open Confirm Trigger
      </button>
      <button type="button" onClick={() => setDrawerOpen(true)}>
        Open Drawer Trigger
      </button>

      <ModalDialog
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="Inspect Metadata"
        description="Keyboard trapped dialog"
      >
        <input aria-label="Dialog field" />
        <button type="button" onClick={() => setModalOpen(false)}>
          Done
        </button>
      </ModalDialog>

      <ConfirmDialog
        open={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        onConfirm={(reason) => {
          setConfirmedReason(reason)
          setConfirmOpen(false)
        }}
        title="Confirm Transfer"
        description="Transfers active review."
        consequenceText="Prior assignee loses active edit ownership."
        requireRationale
        rationaleMinLength={5}
        confirmLabel="Confirm Transfer"
      />

      <Drawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        title="Case Detail Drawer"
        description="Slide-over panel"
      >
        <p>Drawer body</p>
      </Drawer>

      <ActionMenu
        triggerLabel="Row actions"
        menuLabel="Case actions"
        items={[
          { id: 'assign', label: 'Assign case', onSelect: () => setMenuChoice('assign') },
          { id: 'disabled', label: 'Unavailable action', disabled: true, onSelect: () => setMenuChoice('disabled') },
          { id: 'flag', label: 'Flag escalation', onSelect: () => setMenuChoice('flag') },
        ]}
      />

      <Tooltip content="Helpful keyboard hint">
        {(triggerProps) => (
          <button type="button" {...triggerProps}>
            Inspect status
          </button>
        )}
      </Tooltip>

      <Popover
        ariaLabel="Quick filter popover"
        trigger={(triggerProps) => (
          <button type="button" {...triggerProps}>
            Open Filters
          </button>
        )}
      >
        {({ close }) => (
          <div>
            <span>Filter options</span>
            <button type="button" onClick={close}>
              Apply
            </button>
          </div>
        )}
      </Popover>

      <span data-testid="overlay-result">{`${confirmedReason}|${menuChoice}`}</span>
    </div>
  )
}

describe('Phase 1 Shared Design Foundation', () => {
  afterEach(() => {
    cleanup()
    window.localStorage.clear()
    delete document.documentElement.dataset.theme
    delete document.documentElement.dataset.reducedMotion
    vi.useRealTimers()
  })

  it('defines unified Staff Light, Civic Light, Graphite Dark, semantic state, and Devanagari font tokens without heavy background texture', () => {
    const indexCssRaw = readFileSync(path.resolve(process.cwd(), 'src/index.css'), 'utf8')
    expect(indexCssRaw).toContain('html[data-theme="staff"]')
    expect(indexCssRaw).toContain('html[data-theme="citizen"]')
    expect(indexCssRaw).toContain('html[data-theme="graphite"]')
    expect(indexCssRaw).toContain('--ls-brand: #24586d')
    expect(indexCssRaw).toContain('--ls-canvas: #fdfcf9')
    expect(indexCssRaw).toContain('--ls-canvas: #17191c')
    expect(indexCssRaw).toContain('--ls-state-success-fg')
    expect(indexCssRaw).toContain('--ls-state-danger-fg')
    expect(indexCssRaw).toContain('Noto Sans Devanagari')
    expect(indexCssRaw).toContain('.ls-tabular')
    expect(indexCssRaw).toContain('prefers-reduced-motion: reduce')
    expect(indexCssRaw).not.toContain('uiverse.io')
    expect(indexCssRaw).not.toContain('#fca311')
  })

  it('switches data-theme between staff, citizen, and persisted graphite dark and applies reduced motion', () => {
    render(
      <AccessibilityProvider>
        <ThemeProvider defaultSurface="staff">
          <ThemeHarness />
        </ThemeProvider>
      </AccessibilityProvider>,
    )

    expect(document.documentElement.dataset.theme).toBe('staff')
    fireEvent.click(screen.getByRole('button', { name: 'Use Citizen Surface' }))
    expect(document.documentElement.dataset.theme).toBe('citizen')

    fireEvent.click(screen.getByRole('button', { name: 'Enable Graphite' }))
    expect(document.documentElement.dataset.theme).toBe('graphite')
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe('graphite')

    fireEvent.click(screen.getByRole('button', { name: 'Force Reduced Motion' }))
    expect(document.documentElement.dataset.reducedMotion).toBe('true')
  })

  it('prevents duplicate clicks on disabled and loading Button / IconButton controls', () => {
    const onSave = vi.fn()
    const onIcon = vi.fn()

    render(
      <div>
        <Button variant="primary" loading loadingText="Saving..." onClick={onSave}>
          Save
        </Button>
        <IconButton label="Close panel" disabled icon={<PlusSquareIconFallback />} onClick={onIcon} />
      </div>,
    )

    const busyBtn = screen.getByRole('button', { name: 'Saving...' })
    expect(busyBtn).toBeDisabled()
    expect(busyBtn).toHaveAttribute('aria-busy', 'true')
    fireEvent.click(busyBtn)
    expect(onSave).not.toHaveBeenCalled()

    const iconBtn = screen.getByRole('button', { name: 'Close panel' })
    expect(iconBtn).toBeDisabled()
    fireEvent.click(iconBtn)
    expect(onIcon).not.toHaveBeenCalled()
  })

  it('connects FormField labels, hints, and error descriptions cleanly and renders SearchInput / SearchableSelect via keyboard', async () => {
    const onSelect = vi.fn()
    const onSearch = vi.fn()
    const options = [
      { value: 'u1', label: 'Asha Patil', hint: 'Nanded' },
      { value: 'u2', label: 'Rohan Deshmukh', hint: 'Loha' },
    ]

    function SearchHarness() {
      const [text, setText] = useState('')
      const [selected, setSelected] = useState<string | null>(null)
      return (
        <div>
          <FormField label="Tracking reference" required hint="Format: LS-YYYY-XXXX" error="Reference is required">
            {(controlProps) => <Input {...controlProps} value={text} onChange={(e) => setText(e.target.value)} />}
          </FormField>

          <SearchInput
            value={text}
            onChange={setText}
            onDebouncedChange={onSearch}
            debounceMs={10}
            ariaLabel="Filter records"
          />

          <SearchableSelect
            label="Assign citizen"
            options={options}
            selectedValue={selected}
            onSelect={(opt) => {
              setSelected(opt.value)
              onSelect(opt.value)
            }}
          />
        </div>
      )
    }

    render(<SearchHarness />)

    const input = screen.getByLabelText(/Tracking reference/i)
    expect(input).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByRole('alert')).toHaveTextContent('Reference is required')

    const combo = screen.getByRole('combobox', { name: 'Assign citizen' })
    fireEvent.focus(combo)
    fireEvent.keyDown(combo, { key: 'ArrowDown' })
    fireEvent.keyDown(combo, { key: 'Enter' })
    expect(onSelect).toHaveBeenCalledWith('u2')

    const search = screen.getByRole('searchbox', { name: 'Filter records' })
    fireEvent.change(search, { target: { value: 'water' } })
    await waitFor(() => expect(onSearch).toHaveBeenCalledWith('water'))
    fireEvent.click(screen.getByRole('button', { name: 'Clear search' }))
    expect(search).toHaveValue('')
  })

  it('handles Dialog focus return, ConfirmDialog rationale, Drawer, ActionMenu arrow navigation, Popover & Tooltip dismissal', async () => {
    vi.useFakeTimers()
    render(<InteractiveOverlayHarness />)

    const modalTrigger = screen.getByRole('button', { name: 'Open Dialog Trigger' })
    modalTrigger.focus()
    fireEvent.click(modalTrigger)
    act(() => {
      vi.runAllTimers()
    })

    expect(screen.getByRole('dialog', { name: 'Inspect Metadata' })).toBeInTheDocument()
    fireEvent.keyDown(document, { key: 'Escape' })
    act(() => {
      vi.runAllTimers()
    })
    expect(screen.queryByRole('dialog', { name: 'Inspect Metadata' })).not.toBeInTheDocument()
    expect(document.activeElement).toBe(modalTrigger)

    const confirmTrigger = screen.getByRole('button', { name: 'Open Confirm Trigger' })
    fireEvent.click(confirmTrigger)
    act(() => {
      vi.runAllTimers()
    })
    const confirmAction = screen.getByRole('button', { name: 'Confirm Transfer' })
    expect(confirmAction).toBeDisabled()
    fireEvent.change(screen.getByLabelText(/Reason for action/i), {
      target: { value: 'Escalated to Ward B' },
    })
    expect(confirmAction).toBeEnabled()
    await act(async () => {
      fireEvent.click(confirmAction)
    })
    act(() => {
      vi.runAllTimers()
    })

    fireEvent.click(screen.getByRole('button', { name: 'Open Drawer Trigger' }))
    expect(screen.getByRole('dialog', { name: 'Case Detail Drawer' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Close panel' }))
    expect(screen.queryByRole('dialog', { name: 'Case Detail Drawer' })).not.toBeInTheDocument()

    const menuTrigger = screen.getByRole('button', { name: 'Row actions' })
    fireEvent.click(menuTrigger)
    act(() => {
      vi.runAllTimers()
    })
    const menu = screen.getByRole('menu', { name: 'Case actions' })
    fireEvent.keyDown(menu, { key: 'ArrowDown' })
    expect(document.activeElement).toHaveTextContent('Flag escalation')
    fireEvent.click(screen.getByRole('menuitem', { name: 'Flag escalation' }))
    expect(screen.getByTestId('overlay-result')).toHaveTextContent('Escalated to Ward B|flag')

    const tooltipTrigger = screen.getByRole('button', { name: 'Inspect status' })
    fireEvent.focus(tooltipTrigger)
    expect(screen.getByRole('tooltip')).toHaveTextContent('Helpful keyboard hint')
    fireEvent.keyDown(tooltipTrigger, { key: 'Escape' })
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Open Filters' }))
    expect(screen.getByRole('dialog', { name: 'Quick filter popover' })).toBeInTheDocument()
    fireEvent.mouseDown(document.body)
    expect(screen.queryByRole('dialog', { name: 'Quick filter popover' })).not.toBeInTheDocument()
  })

  it('renders semantic StatusPill, StatusBadge, SystemStates, DataTable row isolation, and responsive SplitWorkspace cleanly', async () => {
    const onRowActivate = vi.fn()
    const onNestedButton = vi.fn()
    const onDismissToast = vi.fn()

    const { container } = render(
      <AccessibilityProvider>
        <LocaleProvider>
          <PageContainer measure="fluid">
            <Toolbar
              title={<h1 className="text-xl font-semibold">Inbox</h1>}
              leading={
                <ContextualSelector
                  label="View"
                  mode="segmented"
                  value="all"
                  onChange={() => undefined}
                  options={[
                    { value: 'all', label: 'All' },
                    { value: 'pending', label: 'Needs attention' },
                  ]}
                />
              }
              actions={<AccessibilityDialog />}
            />
            <div className="flex flex-wrap gap-2">
              <StatusPill canonicalStatus="RESOLVED" label="Resolved" />
              <StatusPill canonicalStatus="UNFAMILIAR_ENUM" label="Unknown status" />
              <StatusBadge tone="warning" label="Deadline approaching" />
            </div>
            <InlineNotice tone="info" description="Synced 2 minutes ago" />
            <SplitWorkspace
              listPane={
                <DataTable
                  ariaLabel="Grievance table"
                  getRowKey={(r) => r.id}
                  onRowActivate={onRowActivate}
                  selectedRowKey="1"
                  columns={[
                    { id: 'ref', header: 'Ref', sortable: true, renderCell: (r) => r.ref },
                    {
                      id: 'action',
                      header: 'Action',
                      renderCell: (r) => (
                        <button type="button" onClick={() => onNestedButton(r.id)}>
                          Quick act
                        </button>
                      ),
                    },
                  ]}
                  rows={[{ id: '1', ref: 'LS-2026-0001' }]}
                />
              }
              detailPane={
                <UnavailableStateCard
                  title="Aggregate SLA unavailable"
                  description="Service telemetry is disabled."
                />
              }
            />
            <LoadingStateCard />
            <EmptyStateCard title="Nothing here" description="No items." />
            <ErrorStateCard code={503} />
            <ToastRegion
              toasts={[{ id: 't1', tone: 'success', description: 'Saved draft' }]}
              onDismiss={onDismissToast}
            />
          </PageContainer>
        </LocaleProvider>
      </AccessibilityProvider>,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Quick act' }))
    expect(onNestedButton).toHaveBeenCalledWith('1')
    expect(onRowActivate).not.toHaveBeenCalled()

    const row = screen.getByRole('row', { name: /LS-2026-0001/ })
    fireEvent.click(row)
    expect(onRowActivate).toHaveBeenCalledWith({ id: '1', ref: 'LS-2026-0001' })

    const unknownPill = screen.getByText('Unknown status').closest('[data-status-tone]')
    expect(unknownPill).toHaveAttribute('data-status-tone', 'neutral')

    const splitGrid = container.querySelector('.grid.min-w-0')
    expect(splitGrid?.className).toContain('lg:grid-cols-[minmax(320px,420px)_minmax(0,1fr)]')

    const results = await axe.run(container)
    expect(results.violations).toEqual([])
  })
})
