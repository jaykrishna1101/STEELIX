import React, { useCallback, useContext, useEffect, useId, useMemo, useRef, useState } from 'react'
import { AccessibilityProvider } from '../../accessibility/AccessibilityContext'
import {
  Button,
  ContextualSelector,
  DataTable,
  InlineNotice,
  Popover,
  SearchInput,
  SplitWorkspace,
  StatusBadge,
  Toolbar,
  type BadgeTone,
  type ContextualOption,
  type DataTableColumn,
} from '../../components/ui'
import { WorkspaceShell } from '../../components/WorkspaceShell'
import { useAutoRefresh } from '../../hooks/useAutoRefresh'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { translateCanonicalStatus, translatePriorityLevel } from '../../i18n/i18n'
import { useLocale } from '../../i18n/localeContextState'
import { resolveOfficerTrackingRef } from '../../routes/routeRegistry'
import {
  processAuthCallbackAndRestoreSession,
  signOutAndRedirectToLogin,
  subscribeCitizenAuthState,
  type AuthActionError,
  type CitizenAuthSession,
} from '../../services/authService'
import {
  fetchOfficerGrievanceDetail,
  fetchOfficerWorkQueue,
  LokSunoApiError,
} from '../../services/loksunoApi'
import { StaffScopeContext } from '../../services/staffScopeContext'
import type { PriorityLevel } from '../../types/citizen'
import type {
  AssignmentFilterScope,
  OfficerQueueCaseCardItem,
  OfficerQueueFilters,
  OfficerWorkQueueResponse,
  QueueSortOption,
} from '../../types/officer'
import { fetchDepartmentStaff } from '../assignments/api'
import { BulkAssignmentPanel, type BulkOfficerOption } from '../bulk-assignment'
import { CitizenLoginPage } from '../public/AuthPages'
import { OfficerCaseWorkspace } from './OfficerCaseWorkspace'
import { getOfficerNavItems } from './officerNav'
import {
  loadOfficerWorkspacePrefs,
  saveOfficerWorkspacePrefs,
  type OfficerWorkspacePrefs,
} from './officerPrefs'
import { OfficerShellSkeleton } from './OfficerSkeleton'
import { OfficerWorkloadCalendar } from './OfficerWorkloadCalendar'

const PRIORITY_TIERS: PriorityLevel[] = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']

export type OfficerQueueViewMode = 'work_queue' | 'priority_queue'
type QueueScopeOption = 'all' | 'assigned_to_me' | 'unassigned' | 'priority' | 'due_soon'
type QueueLayoutMode = 'list' | 'calendar'

function priorityTone(priority: PriorityLevel | null): BadgeTone {
  if (priority === 'CRITICAL') return 'danger'
  if (priority === 'HIGH') return 'warning'
  if (priority === 'MEDIUM') return 'info'
  return 'neutral'
}

function statusTone(canonicalStatus: string): BadgeTone {
  const s = canonicalStatus.toUpperCase()
  if (s === 'RESOLVED' || s === 'CLOSED') return 'success'
  if (s === 'ESCALATED' || s === 'REOPENED' || s === 'DISPUTED') return 'danger'
  if (s === 'IN_PROGRESS' || s === 'PENDING_REVIEW') return 'info'
  return 'neutral'
}

function buildInitialFilters(
  viewMode: OfficerQueueViewMode,
  prefs: OfficerWorkspacePrefs,
): OfficerQueueFilters {
  const params =
    typeof window !== 'undefined' ? new URLSearchParams(window.location.search) : null
  const assignedParam = params?.get('assigned_scope')
  const assignedScope: AssignmentFilterScope =
    assignedParam === 'assigned_to_me' || assignedParam === 'unassigned' ? assignedParam : 'all'
  const priorityParam = params?.get('priority')
  const priority: PriorityLevel | '' =
    priorityParam === 'CRITICAL' ||
    priorityParam === 'HIGH' ||
    priorityParam === 'MEDIUM' ||
    priorityParam === 'LOW'
      ? priorityParam
      : ''

  const effectivePriorityMode =
    viewMode === 'priority_queue' ||
    params?.get('view') === 'priority' ||
    params?.get('view') === 'sla'

  return {
    department_id: params?.get('department_id') ?? '',
    status: params?.get('status') ?? '',
    category: params?.get('category') ?? '',
    subcategory: params?.get('subcategory') ?? '',
    jurisdiction_id: params?.get('jurisdiction_id') ?? '',
    assigned_scope: assignedScope,
    priority,
    date_from: params?.get('date_from') ?? '',
    date_to: params?.get('date_to') ?? '',
    search: params?.get('q') ?? '',
    sort: effectivePriorityMode ? 'priority_sla_due' : 'newest',
    limit: prefs.pageSize,
    offset: 0,
  }
}

export interface OfficerWorkQueueContentProps {
  onOpenCase?: (item: OfficerQueueCaseCardItem) => void
  initialViewMode?: OfficerQueueViewMode
  initialTrackingRef?: string | null
}

export const OfficerWorkQueueContent: React.FC<OfficerWorkQueueContentProps> = ({
  onOpenCase,
  initialViewMode = 'work_queue',
  initialTrackingRef = null,
}) => {
  const { t, tDynamic, formatDateTime } = useLocale()
  const baseId = useId()
  const outerStaffScope = useContext(StaffScopeContext)
  const listScrollContainerRef = useRef<HTMLDivElement | null>(null)
  const savedScrollYRef = useRef<number>(0)

  const [authSession, setAuthSession] = useState<CitizenAuthSession | null>(null)
  const [authChecking, setAuthChecking] = useState<boolean>(true)
  const [, setAuthCallbackError] = useState<AuthActionError | null>(null)

  const [prefs, setPrefs] = useState<OfficerWorkspacePrefs>(() => loadOfficerWorkspacePrefs(null))
  const [filters, setFilters] = useState<OfficerQueueFilters>(() =>
    buildInitialFilters(initialViewMode, loadOfficerWorkspacePrefs(null)),
  )
  const [searchDraft, setSearchDraft] = useState<string>(() => filters.search ?? '')
  const [layoutMode, setLayoutMode] = useState<QueueLayoutMode>(() => {
    if (typeof window === 'undefined') return 'list'
    const p = new URLSearchParams(window.location.search)
    return p.get('layout') === 'calendar' || window.location.pathname.startsWith('/officer/calendar')
      ? 'calendar'
      : 'list'
  })
  const [scopeTab, setScopeTab] = useState<QueueScopeOption>(() => {
    if (initialViewMode === 'priority_queue') return 'priority'
    if (typeof window === 'undefined') return 'all'
    const p = new URLSearchParams(window.location.search)
    const v = (p.get('view') ?? '').toLowerCase()
    if (v === 'priority' || v === 'sla' || window.location.pathname.startsWith('/officer/priority') || window.location.pathname.startsWith('/officer/sla')) {
      return 'priority'
    }
    const a = p.get('assigned_scope')
    if (a === 'assigned_to_me' || a === 'unassigned') return a
    return 'all'
  })

  const [queueData, setQueueData] = useState<OfficerWorkQueueResponse | null>(null)
  const [isLoading, setIsLoading] = useState<boolean>(false)
  const [accessDenied, setAccessDenied] = useState<boolean>(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [selectedCase, setSelectedCase] = useState<OfficerQueueCaseCardItem | null>(null)
  const [targetTrackingRef, setTargetTrackingRef] = useState<string | null>(() => {
    if (initialTrackingRef) return initialTrackingRef
    if (typeof window === 'undefined') return null
    return resolveOfficerTrackingRef(window.location.pathname, window.location.search)
  })
  const [directCaseLoading, setDirectCaseLoading] = useState(false)
  const [directCaseError, setDirectCaseError] = useState<string | null>(null)
  const [showBulkAssign, setShowBulkAssign] = useState(false)
  const [bulkOfficers, setBulkOfficers] = useState<BulkOfficerOption[]>([])

  useEffect(() => {
    let active = true
    void processAuthCallbackAndRestoreSession().then((res) => {
      if (!active) return
      setAuthSession(res.session)
      if (res.session?.userId) {
        const userPrefs = loadOfficerWorkspacePrefs(res.session.userId)
        setPrefs(userPrefs)
        setFilters((prev) => ({ ...prev, limit: userPrefs.pageSize }))
      }
      if (res.callbackOutcome === 'error' && res.error) {
        setAuthCallbackError(res.error)
      }
      setAuthChecking(false)
    })

    const unsubscribe = subscribeCitizenAuthState((nextSession) => {
      if (!active) return
      setAuthSession(nextSession)
      if (!nextSession) {
        setQueueData(null)
        setAccessDenied(false)
        setLoadError(null)
        setSelectedCase(null)
      } else if (nextSession.userId) {
        const userPrefs = loadOfficerWorkspacePrefs(nextSession.userId)
        setPrefs(userPrefs)
        setFilters((prev) => ({ ...prev, limit: userPrefs.pageSize }))
      }
    })

    return () => {
      active = false
      unsubscribe()
    }
  }, [])

  const isSupervisor = useMemo(() => {
    if (outerStaffScope) return outerStaffScope.isSupervisor
    const roles = queueData?.staff_roles ?? []
    return roles.some((r) => ['supervisor', 'admin', 'platform_admin'].includes(r.toLowerCase()))
  }, [outerStaffScope, queueData?.staff_roles])

  const effectiveStaffScope = useMemo(() => {
    if (outerStaffScope) return outerStaffScope
    if (!queueData) return null
    return {
      actorUserId: queueData.actor_user_id,
      primaryRole: (isSupervisor ? 'supervisor' : 'officer') as 'supervisor' | 'officer',
      isSupervisor,
      isAdmin: queueData.staff_roles.includes('admin'),
      assignments: queueData.permitted_departments.map((d) => ({
        assignment_id: `${d.department_id}:${d.jurisdiction_id ?? 'all'}`,
        role: (d.role.toLowerCase() === 'admin'
          ? 'admin'
          : d.role.toLowerCase() === 'supervisor'
            ? 'supervisor'
            : 'officer') as 'officer' | 'supervisor' | 'admin',
        department_id: d.department_id,
        department_code: d.department_code,
        department_name: d.department_name,
        jurisdiction_id: d.jurisdiction_id,
        jurisdiction_name: d.jurisdiction_name,
        is_active: true,
      })),
      permittedDepartments: queueData.permitted_departments,
    }
  }, [outerStaffScope, queueData, isSupervisor])

  const loadQueue = useCallback(
    async (silent = false) => {
      if (!silent) {
        setIsLoading(true)
        setLoadError(null)
        setAccessDenied(false)
      }
      try {
        const response = await fetchOfficerWorkQueue(filters)
        setQueueData(response)
      } catch (err) {
        if (!silent) {
          if (err instanceof LokSunoApiError && err.status === 403) {
            setAccessDenied(true)
            setQueueData(null)
          } else if (err instanceof LokSunoApiError && err.message) {
            setLoadError(err.message)
          } else {
            setLoadError(t('officerQueue.loadError'))
          }
        }
      } finally {
        if (!silent) {
          setIsLoading(false)
        }
      }
    },
    [filters, t],
  )

  useEffect(() => {
    if (!authSession?.isAuthenticated || layoutMode === 'calendar') return
    const timer = window.setTimeout(() => {
      void loadQueue()
    }, 0)
    return () => window.clearTimeout(timer)
  }, [authSession?.isAuthenticated, authSession?.userId, layoutMode, loadQueue])

  useAutoRefresh(
    () => loadQueue(true),
    Boolean(authSession?.isAuthenticated && !accessDenied && layoutMode === 'list'),
    10000,
  )

  const uniqueCategories = useMemo(() => {
    const items = queueData?.filter_options.categories ?? []
    return Array.from(new Set(items.map((c) => c.category_name)))
  }, [queueData])

  const availableSubcategories = useMemo(() => {
    const items = queueData?.filter_options.categories ?? []
    const subs = new Set<string>()
    for (const c of items) {
      if (!filters.category || c.category_name === filters.category) {
        subs.add(c.subcategory)
      }
    }
    return Array.from(subs)
  }, [filters.category, queueData])

  const updateFilter = <K extends keyof OfficerQueueFilters>(
    key: K,
    value: OfficerQueueFilters[K],
  ) => {
    setFilters((prev) => ({
      ...prev,
      [key]: value,
      ...(key === 'category' ? { subcategory: '' } : {}),
      offset: 0,
    }))
  }

  const handleScopeTabChange = (next: QueueScopeOption) => {
    setScopeTab(next)
    setLayoutMode('list')
    if (next === 'assigned_to_me' || next === 'unassigned') {
      setFilters((prev) => ({
        ...prev,
        assigned_scope: next,
        sort: prev.sort ?? 'newest',
        offset: 0,
      }))
    } else if (next === 'priority' || next === 'due_soon') {
      setFilters((prev) => ({
        ...prev,
        assigned_scope: 'all',
        sort: next === 'due_soon' ? 'priority_sla_due' : 'priority_oldest',
        offset: 0,
      }))
    } else {
      setFilters((prev) => ({
        ...prev,
        assigned_scope: 'all',
        priority: '',
        sort: 'newest',
        offset: 0,
      }))
    }
  }

  const handleResetFilters = () => {
    setSearchDraft('')
    setScopeTab('all')
    setFilters(buildInitialFilters(initialViewMode, prefs))
  }

  const updatePref = <K extends keyof OfficerWorkspacePrefs>(
    key: K,
    value: OfficerWorkspacePrefs[K],
  ) => {
    const nextPrefs = { ...prefs, [key]: value }
    setPrefs(nextPrefs)
    saveOfficerWorkspacePrefs(authSession?.userId, nextPrefs)
    if (key === 'pageSize') {
      setFilters((prev) => ({ ...prev, limit: value as number, offset: 0 }))
    }
  }

  useEffect(() => {
    if (typeof window === 'undefined') return
    const syncRefFromUrl = () => {
      const nextRef = resolveOfficerTrackingRef(window.location.pathname, window.location.search)
      setTargetTrackingRef(nextRef)
      if (!nextRef) {
        setDirectCaseLoading(false)
        setSelectedCase(null)
        setDirectCaseError(null)
      }
    }
    window.addEventListener('popstate', syncRefFromUrl)
    return () => window.removeEventListener('popstate', syncRefFromUrl)
  }, [])

  useEffect(() => {
    if (!authSession?.isAuthenticated || !targetTrackingRef) return
    if (
      selectedCase &&
      (selectedCase.tracking_ref === targetTrackingRef || selectedCase.id === targetTrackingRef)
    ) {
      return
    }
    let active = true
    const timer = window.setTimeout(() => {
      if (!active) return
      const existing = queueData?.items.find(
        (item) => item.tracking_ref === targetTrackingRef || item.id === targetTrackingRef,
      )
      if (existing) {
        setDirectCaseLoading(false)
        setDirectCaseError(null)
        setSelectedCase(existing)
        return
      }
      setDirectCaseLoading(true)
      setDirectCaseError(null)
      void fetchOfficerGrievanceDetail(targetTrackingRef, authSession.userId ?? undefined)
        .then((loadedCase) => {
          if (!active) return
          setSelectedCase(loadedCase)
        })
        .catch((err) => {
          if (!active) return
          if (err instanceof LokSunoApiError) {
            setDirectCaseError(err.message)
          } else {
            setDirectCaseError('Unable to load the requested grievance case.')
          }
        })
        .finally(() => {
          if (active) setDirectCaseLoading(false)
        })
    }, 0)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [authSession?.isAuthenticated, authSession?.userId, queueData?.items, selectedCase, targetTrackingRef])

  const handleOpenCase = (item: OfficerQueueCaseCardItem) => {
    if (onOpenCase) {
      onOpenCase(item)
      return
    }
    if (typeof window !== 'undefined') {
      savedScrollYRef.current = window.scrollY
    }
    setDirectCaseError(null)
    setSelectedCase(item)
    setTargetTrackingRef(item.tracking_ref)
    if (
      typeof window !== 'undefined' &&
      window.history?.pushState &&
      window.location.pathname.startsWith('/officer')
    ) {
      const targetUrl = `/officer/grievances/${encodeURIComponent(item.tracking_ref)}`
      if (window.location.pathname !== targetUrl) {
        window.history.pushState({}, '', targetUrl)
      }
    }
  }

  const handleCloseCaseWorkspace = () => {
    setDirectCaseLoading(false)
    setSelectedCase(null)
    setTargetTrackingRef(null)
    setDirectCaseError(null)
    if (typeof window !== 'undefined') {
      if (window.history?.pushState) {
        const currentPath = window.location.pathname
        const params = new URLSearchParams(window.location.search)
        if (currentPath.startsWith('/officer/grievances/') || params.has('trackingRef') || params.has('ref')) {
          params.delete('trackingRef')
          params.delete('ref')
          const nextPath = currentPath.startsWith('/officer/grievances/') ? '/officer/grievances' : currentPath
          const nextQs = params.toString()
          window.history.pushState({}, '', nextQs ? `${nextPath}?${nextQs}` : nextPath)
        }
      }
      window.requestAnimationFrame(() => {
        window.scrollTo({ top: savedScrollYRef.current })
      })
    }
  }

  const handleToggleBulkAssign = () => {
    if (!isSupervisor) return
    const next = !showBulkAssign
    setShowBulkAssign(next)
    const firstDept = queueData?.permitted_departments[0]?.department_id
    if (next && firstDept && bulkOfficers.length === 0) {
      void fetchDepartmentStaff(firstDept)
        .then((res) => {
          setBulkOfficers(
            res.staff.map((s) => ({
              userId: s.user_id,
              label: s.display_name || s.role,
            })),
          )
        })
        .catch(() => setBulkOfficers([]))
    }
  }

  const activeAdvancedFilterCount = useMemo(() => {
    return [
      filters.department_id,
      filters.status,
      filters.category,
      filters.subcategory,
      filters.jurisdiction_id,
      filters.priority,
      filters.date_from,
      filters.date_to,
    ].filter(Boolean).length
  }, [filters])

  const displayedItems = useMemo(() => {
    const items = queueData?.items ?? []
    if (scopeTab === 'due_soon') {
      return items.filter((item) => Boolean(item.sla_due_at))
    }
    return items
  }, [queueData?.items, scopeTab])

  const pageSize = filters.limit ?? prefs.pageSize ?? 20
  const startIndex = queueData && queueData.total_count > 0 ? queueData.offset + 1 : 0
  const endIndex = queueData ? queueData.offset + displayedItems.length : 0

  const scopeOptions: ContextualOption[] = useMemo(
    () => [
      { value: 'all', label: t('officerQueue.assignmentAll') },
      { value: 'assigned_to_me', label: t('officerQueue.assignmentMine') },
      { value: 'unassigned', label: t('officerQueue.assignmentUnassigned') },
      { value: 'priority', label: 'Priority Tiers' },
      { value: 'due_soon', label: 'SLA Due' },
    ],
    [t],
  )

  const columns: DataTableColumn<OfficerQueueCaseCardItem>[] = useMemo(
    () => [
      {
        id: 'tracking_ref',
        header: 'Reference',
        renderCell: (row) => (
          <span translate="no" className="notranslate font-mono text-xs font-semibold text-[var(--ls-ink)]">
            {row.tracking_ref}
          </span>
        ),
      },
      {
        id: 'issue',
        header: 'Issue & Location',
        renderCell: (row) => (
          <div className="min-w-0 max-w-md">
            <div translate="no" data-private-content="true" className="notranslate truncate text-sm font-medium text-[var(--ls-ink)]">
              {row.title}
            </div>
            <div className="truncate text-xs text-[var(--ls-muted)]">
              {row.category_name} · {row.taluka_name} ({row.locality})
            </div>
          </div>
        ),
      },
      {
        id: 'assignee',
        header: 'Assignment',
        renderCell: (row) => (
          <span className="text-xs text-[var(--ls-ink-secondary)]">
            {row.is_assigned_to_me
              ? t('officerQueue.assignedToYou')
              : row.assigned_officer_id
                ? 'Assigned'
                : 'Unassigned'}
          </span>
        ),
      },
      {
        id: 'priority',
        header: 'Priority',
        renderCell: (row) => (
          <StatusBadge
            label={
              row.priority
                ? translatePriorityLevel(tDynamic, row.priority)
                : t('officerQueue.priorityMissing')
            }
            tone={priorityTone(row.priority)}
          />
        ),
      },
      {
        id: 'status',
        header: 'Status',
        renderCell: (row) => (
          <StatusBadge
            label={translateCanonicalStatus(tDynamic, row.canonical_status, row.status_label)}
            tone={statusTone(row.canonical_status)}
          />
        ),
      },
      {
        id: 'sla',
        header: 'SLA Due',
        renderCell: (row) => (
          <span className="whitespace-nowrap font-mono text-xs text-[var(--ls-muted)] tabular-nums">
            {row.sla_due_at ? formatDateTime(row.sla_due_at) : t('officerQueue.slaMissing')}
          </span>
        ),
      },
      {
        id: 'action',
        header: 'Action',
        align: 'right',
        renderCell: (row) => (
          <Button
            size="sm"
            variant="ghost"
            onClick={(e) => {
              e.stopPropagation()
              handleOpenCase(row)
            }}
          >
            Open case
          </Button>
        ),
      },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [formatDateTime, t, tDynamic],
  )

  if (authChecking) {
    return <OfficerShellSkeleton label={t('officerQueue.loading')} activePath="/officer/grievances" />
  }

  if (!authSession?.isAuthenticated) {
    return (
      <div className="min-h-screen bg-[var(--ls-surface-paper)]">
        <div className="mx-auto max-w-md px-4 pt-6 text-center text-xs text-[var(--ls-muted)]">
          {t('officerQueue.authNotice')}
        </div>
        <CitizenLoginPage initialMode="officer" />
      </div>
    )
  }

  const pageTitle =
    scopeTab === 'priority' ? 'Priority & SLA Grievances' : 'Grievances'

  const isSplitPaneOpen = Boolean(selectedCase)

  const toolbarLeading = (
    <div className="flex flex-wrap items-center gap-2">
      <ContextualSelector
        label="Assignment and SLA filter"
        value={scopeTab}
        options={scopeOptions}
        onChange={(next) => handleScopeTabChange(next as QueueScopeOption)}
      />
      <ContextualSelector
        label="Workspace layout"
        mode="segmented"
        value={layoutMode}
        options={[
          { value: 'list', label: 'List' },
          { value: 'calendar', label: 'Calendar' },
        ]}
        onChange={(next) => setLayoutMode(next as QueueLayoutMode)}
      />
    </div>
  )

  const toolbarActions = (
    <div className={isSplitPaneOpen ? 'flex w-full flex-wrap items-center gap-1.5' : 'flex flex-wrap items-center gap-2'}>
      {layoutMode === 'list' && (
        <>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              updateFilter('search', searchDraft)
            }}
            className={
              isSplitPaneOpen
                ? 'flex min-w-0 flex-1 items-center gap-1.5'
                : 'flex min-w-0 max-w-full flex-wrap items-center gap-1.5'
            }
          >
            <SearchInput
              value={searchDraft}
              onChange={setSearchDraft}
              ariaLabel={t('officerQueue.searchLabel')}
              placeholder={t('officerQueue.searchPlaceholder')}
              className={isSplitPaneOpen ? 'min-w-[120px] flex-1' : 'w-40 sm:w-48'}
            />
            <Button type="submit" size="sm" variant="secondary">
              {t('officerQueue.applySearch')}
            </Button>
          </form>

          <Popover
            ariaLabel={t('officerQueue.filtersAriaLabel')}
            align="right"
            panelClassName="w-80 sm:w-96 p-4 space-y-3"
            trigger={(triggerProps) => (
              <Button size="sm" variant="secondary" {...triggerProps}>
                Filters{activeAdvancedFilterCount > 0 ? ` (${activeAdvancedFilterCount})` : ''}
              </Button>
            )}
          >
                  {({ close }) => (
                    <div className="space-y-3 text-xs">
                      <div className="flex items-center justify-between border-b border-[var(--ls-divider)] pb-2">
                        <span className="font-semibold text-[var(--ls-ink)]">Filter & Sort</span>
                        <button
                          type="button"
                          onClick={() => {
                            handleResetFilters()
                            close()
                          }}
                          className="text-xs font-medium text-[var(--ls-brand-700)] hover:underline"
                        >
                          {t('officerQueue.resetFilters')}
                        </button>
                      </div>

                      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                        <div>
                          <label htmlFor={`${baseId}-dept`} className="block font-medium text-[var(--ls-ink)]">
                            {t('officerQueue.departmentLabel')}
                          </label>
                          <select
                            id={`${baseId}-dept`}
                            value={filters.department_id ?? ''}
                            onChange={(e) => updateFilter('department_id', e.target.value)}
                            className="mt-1 w-full rounded border border-[var(--ls-border)] bg-white px-2 py-1.5 text-xs"
                          >
                            <option value="">{t('officerQueue.allDepartments')}</option>
                            {(queueData?.filter_options.departments ?? []).map((dept) => (
                              <option key={`${dept.department_id}-${dept.role}`} value={dept.department_id}>
                                {dept.department_name}
                              </option>
                            ))}
                          </select>
                        </div>

                        <div>
                          <label htmlFor={`${baseId}-status`} className="block font-medium text-[var(--ls-ink)]">
                            {t('officerQueue.statusLabel')}
                          </label>
                          <select
                            id={`${baseId}-status`}
                            value={filters.status ?? ''}
                            onChange={(e) => updateFilter('status', e.target.value)}
                            className="mt-1 w-full rounded border border-[var(--ls-border)] bg-white px-2 py-1.5 text-xs"
                          >
                            <option value="">{t('officerQueue.allStatuses')}</option>
                            {(queueData?.filter_options.statuses ?? []).map((st) => (
                              <option key={st} value={st}>
                                {translateCanonicalStatus(tDynamic, st, st)}
                              </option>
                            ))}
                          </select>
                        </div>

                        <div>
                          <label htmlFor={`${baseId}-category`} className="block font-medium text-[var(--ls-ink)]">
                            {t('officerQueue.categoryLabel')}
                          </label>
                          <select
                            id={`${baseId}-category`}
                            value={filters.category ?? ''}
                            onChange={(e) => updateFilter('category', e.target.value)}
                            className="mt-1 w-full rounded border border-[var(--ls-border)] bg-white px-2 py-1.5 text-xs"
                          >
                            <option value="">{t('officerQueue.allCategories')}</option>
                            {uniqueCategories.map((catName) => (
                              <option key={catName} value={catName}>
                                {catName}
                              </option>
                            ))}
                          </select>
                        </div>

                        <div>
                          <label htmlFor={`${baseId}-subcategory`} className="block font-medium text-[var(--ls-ink)]">
                            {t('officerQueue.subcategoryLabel')}
                          </label>
                          <select
                            id={`${baseId}-subcategory`}
                            value={filters.subcategory ?? ''}
                            onChange={(e) => updateFilter('subcategory', e.target.value)}
                            className="mt-1 w-full rounded border border-[var(--ls-border)] bg-white px-2 py-1.5 text-xs"
                          >
                            <option value="">{t('officerQueue.allSubcategories')}</option>
                            {availableSubcategories.map((sub) => (
                              <option key={sub} value={sub}>
                                {sub}
                              </option>
                            ))}
                          </select>
                        </div>

                        <div>
                          <label htmlFor={`${baseId}-jurisdiction`} className="block font-medium text-[var(--ls-ink)]">
                            {t('officerQueue.jurisdictionLabel')}
                          </label>
                          <select
                            id={`${baseId}-jurisdiction`}
                            value={filters.jurisdiction_id ?? ''}
                            onChange={(e) => updateFilter('jurisdiction_id', e.target.value)}
                            className="mt-1 w-full rounded border border-[var(--ls-border)] bg-white px-2 py-1.5 text-xs"
                          >
                            <option value="">All jurisdictions</option>
                            {(queueData?.filter_options.jurisdictions ?? []).map((j) => (
                              <option key={j.id} value={j.id}>
                                {j.name}
                              </option>
                            ))}
                          </select>
                        </div>

                        <div>
                          <label htmlFor={`${baseId}-sort`} className="block font-medium text-[var(--ls-ink)]">
                            {t('officerQueue.sortLabel')}
                          </label>
                          <select
                            id={`${baseId}-sort`}
                            value={filters.sort ?? 'newest'}
                            onChange={(e) => updateFilter('sort', e.target.value as QueueSortOption)}
                            className="mt-1 w-full rounded border border-[var(--ls-border)] bg-white px-2 py-1.5 text-xs"
                          >
                            <option value="newest">{t('officerQueue.sortNewest')}</option>
                            <option value="oldest">{t('officerQueue.sortOldest')}</option>
                            <option value="recently_updated">{t('officerQueue.sortRecentlyUpdated')}</option>
                            <option value="priority_oldest">{t('officerPriority.sortPriorityOldest')}</option>
                            <option value="priority_sla_due">{t('officerPriority.sortPrioritySla')}</option>
                          </select>
                        </div>

                        <div>
                          <label htmlFor={`${baseId}-date-from`} className="block font-medium text-[var(--ls-ink)]">
                            {t('officerQueue.dateFromLabel')}
                          </label>
                          <input
                            id={`${baseId}-date-from`}
                            type="date"
                            value={filters.date_from ?? ''}
                            onChange={(e) => updateFilter('date_from', e.target.value)}
                            className="mt-1 w-full rounded border border-[var(--ls-border)] bg-white px-2 py-1.5 text-xs"
                          />
                        </div>

                        <div>
                          <label htmlFor={`${baseId}-date-to`} className="block font-medium text-[var(--ls-ink)]">
                            {t('officerQueue.dateToLabel')}
                          </label>
                          <input
                            id={`${baseId}-date-to`}
                            type="date"
                            value={filters.date_to ?? ''}
                            onChange={(e) => updateFilter('date_to', e.target.value)}
                            className="mt-1 w-full rounded border border-[var(--ls-border)] bg-white px-2 py-1.5 text-xs"
                          />
                        </div>
                      </div>
                    </div>
                  )}
                </Popover>

                <Popover
                  ariaLabel="Display options"
                  align="right"
                  panelClassName="w-60 p-3.5 space-y-3"
                  trigger={(triggerProps) => (
                    <Button size="sm" variant="secondary" {...triggerProps}>
                      Display
                    </Button>
                  )}
                >
                  {() => (
                    <div className="space-y-3 text-xs">
                      <div>
                        <span className="block font-semibold text-[var(--ls-ink)]">Density</span>
                        <div className="mt-1.5 flex gap-1.5">
                          {(['compact', 'comfortable'] as const).map((mode) => (
                            <Button
                              key={mode}
                              size="sm"
                              variant={prefs.density === mode ? 'primary' : 'secondary'}
                              onClick={() => updatePref('density', mode)}
                            >
                              {mode === 'compact' ? 'Compact' : 'Comfortable'}
                            </Button>
                          ))}
                        </div>
                      </div>
                      <div>
                        <label htmlFor={`${baseId}-pagesize`} className="block font-semibold text-[var(--ls-ink)]">
                          Rows per page
                        </label>
                        <select
                          id={`${baseId}-pagesize`}
                          value={prefs.pageSize}
                          onChange={(e) =>
                            updatePref('pageSize', Number(e.target.value) as 10 | 20 | 50)
                          }
                          className="mt-1 w-full rounded border border-[var(--ls-border)] bg-white px-2 py-1.5 text-xs"
                        >
                          <option value={10}>10</option>
                          <option value={20}>20</option>
                          <option value={50}>50</option>
                        </select>
                      </div>
                    </div>
                  )}
                </Popover>

                {isSupervisor && (
                  <Button size="sm" variant="secondary" onClick={handleToggleBulkAssign}>
                    {showBulkAssign ? 'Hide Bulk Assign' : 'Bulk Assign'}
                  </Button>
                )}
              </>
            )}
    </div>
  )

  const listPane = (
    <div ref={listScrollContainerRef} className="space-y-4">
      {isSplitPaneOpen ? (
        <div className="space-y-2 rounded-lg border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-2.5">
          {toolbarLeading}
          {toolbarActions}
        </div>
      ) : (
        <Toolbar leading={toolbarLeading} actions={toolbarActions} />
      )}

      {layoutMode === 'calendar' ? (
        <OfficerWorkloadCalendar embedded />
      ) : (
        <>
          {scopeTab === 'priority' && queueData && (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                {(
                  [
                    { key: '' as const, count: queueData.priority_counts?.total ?? queueData.total_count, label: t('officerPriority.summaryAll') },
                    ...PRIORITY_TIERS.map((tier) => ({
                      key: tier,
                      count:
                        queueData.priority_counts?.[tier.toLowerCase() as 'critical' | 'high' | 'medium' | 'low'] ??
                        queueData.items.filter((i) => i.priority === tier).length,
                      label: translatePriorityLevel(tDynamic, tier),
                    })),
                  ] as const
                ).map((summary) => {
                  const active = (filters.priority ?? '') === summary.key
                  return (
                    <button
                      key={summary.key || 'ALL'}
                      type="button"
                      aria-pressed={active}
                      onClick={() => updateFilter('priority', summary.key)}
                      className={`inline-flex items-center gap-2 rounded-md border px-3 py-1.5 text-xs font-medium transition-colors ${
                        active
                          ? 'border-[var(--ls-brand-800)] bg-[var(--ls-brand-100)] text-[var(--ls-ink)]'
                          : 'border-[var(--ls-divider)] bg-[var(--ls-surface)] text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]'
                      }`}
                    >
                      <span>{summary.label}</span>
                      <span className="font-mono font-semibold tabular-nums">{summary.count}</span>
                    </button>
                  )
                })}
                {(queueData.priority_counts?.unspecified ?? 0) > 0 && (
                  <span className="inline-flex items-center gap-2 rounded-md border border-[var(--ls-divider)] bg-[var(--ls-surface-muted)] px-3 py-1.5 text-xs text-[var(--ls-muted)]">
                    <span>{t('officerPriority.unspecifiedTier')}</span>
                    <span className="font-mono font-semibold tabular-nums">
                      {queueData.priority_counts?.unspecified}
                    </span>
                  </span>
                )}
              </div>
              <p className="text-xs text-[var(--ls-muted)]">
                {t('officerPriority.slaSeparationNote')}
              </p>
            </div>
          )}

          {loadError && (
            <InlineNotice
              tone="danger"
              title="Unable to load grievances"
              description={loadError}
              actionLabel={t('common.retry')}
              onAction={() => void loadQueue()}
            />
          )}

          {isSupervisor && showBulkAssign && queueData && queueData.items.length > 0 && (
            <BulkAssignmentPanel
              candidates={queueData.items.map((c) => ({
                id: c.id,
                trackingRef: c.tracking_ref,
                title: c.title,
              }))}
              officers={bulkOfficers}
              onCompleted={() => void loadQueue()}
            />
          )}

          <DataTable
            ariaLabel={t('officerQueue.heading')}
            columns={columns}
            rows={displayedItems}
            getRowKey={(row) => row.id}
            selectedRowKey={selectedCase?.id ?? null}
            onRowActivate={handleOpenCase}
            density={prefs.density}
            loading={isLoading}
            loadingState={
              <div
                role="status"
                aria-label={t('officerQueue.loading')}
                className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-6 text-xs text-[var(--ls-muted)]"
              >
                {t('officerQueue.loading')}
              </div>
            }
            emptyState={
              <div className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-8 text-center">
                <p className="text-sm font-medium text-[var(--ls-ink)]">
                  {t('officerQueue.emptyTitle')}
                </p>
                <p className="mt-1 text-xs text-[var(--ls-muted)]">{t('officerQueue.emptyBody')}</p>
              </div>
            }
          />

          {queueData && queueData.total_count > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] px-4 py-2.5 text-xs text-[var(--ls-ink)]">
              <span>
                {t('officerQueue.paginationRange', {
                  start: startIndex,
                  end: endIndex,
                  total: queueData.total_count,
                })}
              </span>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={queueData.offset <= 0}
                  onClick={() =>
                    setFilters((prev) => ({
                      ...prev,
                      offset: Math.max(0, (prev.offset ?? 0) - pageSize),
                    }))
                  }
                >
                  {t('officerQueue.prevPage')}
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={!queueData.has_more}
                  onClick={() =>
                    setFilters((prev) => ({
                      ...prev,
                      offset: (prev.offset ?? 0) + pageSize,
                    }))
                  }
                >
                  {t('officerQueue.nextPage')}
                </Button>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )

  return (
    <StaffScopeContext.Provider value={effectiveStaffScope}>
      <WorkspaceShell
        workspaceLabel={isSupervisor ? 'OFFICER & SUPERVISOR WORKSPACE' : 'OFFICER WORKSPACE'}
        breadcrumb="LOKSUNO / OFFICER / GRIEVANCES"
        title={pageTitle}
        subtitle={
          queueData
            ? t('officerQueue.scopeSummary', {
                departments: queueData.permitted_departments.map((d) => d.department_name).join(', '),
                roles: queueData.staff_roles.join(', '),
              })
            : t('officerQueue.subtitle')
        }
        navItems={getOfficerNavItems('/officer/grievances', { isSupervisor })}
        userLabel={authSession.email}
        onSignOut={() => void signOutAndRedirectToLogin()}
        helpHref="/help"
      >
        <div className="space-y-4">
          {directCaseLoading &&
            !(
              selectedCase &&
              (selectedCase.tracking_ref === targetTrackingRef || selectedCase.id === targetTrackingRef)
            ) && (
            <InlineNotice
              tone="info"
              title="Loading requested grievance case"
              description={`Fetching authorized case record for ${targetTrackingRef ?? ''}...`}
            />
          )}

          {directCaseError && (
            <InlineNotice
              tone="danger"
              title="Unable to open grievance case"
              description={directCaseError}
              onDismiss={handleCloseCaseWorkspace}
            />
          )}

          {accessDenied ? (
            <section
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 p-6 shadow-xs"
            >
              <h2 className="text-base font-semibold text-red-900">
                {t('officerQueue.accessDeniedHeading')}
              </h2>
              <p className="mt-1.5 text-sm text-red-800">{t('officerQueue.accessDeniedBody')}</p>
            </section>
          ) : (
            <SplitWorkspace
              listPane={listPane}
              detailPane={
                selectedCase ? (
                  <OfficerCaseWorkspace
                    item={selectedCase}
                    onClose={handleCloseCaseWorkspace}
                    onCaseUpdated={() => void loadQueue()}
                  />
                ) : undefined
              }
            />
          )}
        </div>
      </WorkspaceShell>
    </StaffScopeContext.Provider>
  )
}

export function OfficerWorkQueuePage({
  onOpenCase,
  initialViewMode = 'work_queue',
  initialTrackingRef = null,
}: OfficerWorkQueueContentProps) {
  return (
    <AccessibilityProvider>
      <LocaleProvider>
        <OfficerWorkQueueContent
          onOpenCase={onOpenCase}
          initialViewMode={initialViewMode}
          initialTrackingRef={initialTrackingRef}
        />
      </LocaleProvider>
    </AccessibilityProvider>
  )
}
