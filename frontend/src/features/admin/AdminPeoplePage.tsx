import React, { useCallback, useEffect, useMemo, useState } from 'react'
import { WorkspaceShell } from '../../components/WorkspaceShell'
import {
  Button,
  ConfirmDialog,
  ContextualSelector,
  DataTable,
  Drawer,
  FormField,
  InlineNotice,
  Input,
  ModalDialog,
  SearchInput,
  Select,
  StatusBadge,
  Toolbar,
  type BadgeTone,
  type DataTableColumn,
} from '../../components/ui'
import {
  appointExistingOfficer,
  fetchAdminOptions,
  fetchAdminSummary,
  fetchAdminUsers,
  inviteAndAppointOfficer,
} from '../../services/adminApi'
import type {
  AdminDepartmentOption,
  AdminJurisdictionOption,
  AdminSummary,
  AdminUserListItem,
  AdminUserStatus,
  AdminUserType,
} from '../../types/admin'
import { provisionStaffRole } from '../access-hierarchy/api'
import type { ProvisionAction } from '../access-hierarchy/types'
import { navigateSpa } from '../ai-support/tourEngine'
import { AdminAuthStateView } from './AdminAuthGate'
import { getAdminNavItems } from './adminNav'
import { useAdminSessionGate } from './useAdminSessionGate'

type PeopleViewTab = 'all' | 'citizen' | 'officer' | 'admin'
type OfficerStatusFilter = 'all' | 'active' | 'inactive'

const PAGE_SIZE = 20

function getRoleBadgeTone(userType: AdminUserType): BadgeTone {
  switch (userType) {
    case 'Admin':
      return 'info'
    case 'Officer':
      return 'info'
    default:
      return 'neutral'
  }
}

function getStatusBadgeTone(status: AdminUserStatus): BadgeTone {
  switch (status) {
    case 'Active':
      return 'success'
    case 'Pending':
      return 'warning'
    default:
      return 'neutral'
  }
}

function normalizeViewTab(raw?: string | null): PeopleViewTab {
  const key = (raw ?? '').trim().toLowerCase()
  if (key === 'citizen' || key === 'citizens') return 'citizen'
  if (key === 'officer' || key === 'officers') return 'officer'
  if (key === 'admin' || key === 'admins') return 'admin'
  return 'all'
}

export interface AdminPeoplePageProps {
  initialView?: string | null
  selectedMemberKey?: string | null
  activeNavPath?: string
}

export const AdminPeoplePage: React.FC<AdminPeoplePageProps> = ({
  initialView = 'all',
  selectedMemberKey = null,
  activeNavPath = '/admin/people',
}) => {
  const auth = useAdminSessionGate()

  const [summary, setSummary] = useState<AdminSummary>({
    total_users: 0,
    total_officers: 0,
    active_officers: 0,
  })
  const [users, setUsers] = useState<AdminUserListItem[]>([])
  const [totalUsersCount, setTotalUsersCount] = useState(0)
  const [departments, setDepartments] = useState<AdminDepartmentOption[]>([])
  const [jurisdictions, setJurisdictions] = useState<AdminJurisdictionOption[]>([])

  const [viewTab, setViewTab] = useState<PeopleViewTab>(() => normalizeViewTab(initialView))
  const [officerStatus, setOfficerStatus] = useState<OfficerStatusFilter>('all')
  const [departmentId, setDepartmentId] = useState('')
  const [jurisdictionId, setJurisdictionId] = useState('')
  const [searchInput, setSearchInput] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [offset, setOffset] = useState(0)

  const [loading, setLoading] = useState(false)
  const [isMobileDirectory, setIsMobileDirectory] = useState<boolean>(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false
    return window.matchMedia('(max-width: 767px)').matches
  })

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return
    const mq = window.matchMedia('(max-width: 767px)')
    const sync = () => setIsMobileDirectory(mq.matches)
    sync()
    if (typeof mq.addEventListener === 'function') {
      mq.addEventListener('change', sync)
      return () => mq.removeEventListener('change', sync)
    }
    return undefined
  }, [])
  const [pageError, setPageError] = useState<string | null>(null)
  const [optionsError, setOptionsError] = useState<string | null>(null)
  const [bannerMessage, setBannerMessage] = useState<string | null>(null)

  // Selected member inspection state (/admin/people/:memberKey)
  const [inspectedMember, setInspectedMember] = useState<AdminUserListItem | null>(null)
  const [memberLookupLoading, setMemberLookupLoading] = useState(false)
  const [memberLookupError, setMemberLookupError] = useState<string | null>(null)

  // Staff role provisioning drawer controls (BL-07 verified)
  const [provAction, setProvAction] = useState<ProvisionAction>('ASSIGN')
  const [provRole, setProvRole] = useState<'officer' | 'supervisor' | 'admin'>('officer')
  const [provDeptId, setProvDeptId] = useState('')
  const [provJurId, setProvJurId] = useState('')
  const [provReason, setProvReason] = useState('')
  const [provConfirmOpen, setProvConfirmOpen] = useState(false)
  const [provBusy, setProvBusy] = useState(false)
  const [provError, setProvError] = useState<string | null>(null)

  // Add Officer Modal + independent debounced backend user picker
  const [isModalOpen, setIsModalOpen] = useState(false)
  const [modalMode, setModalMode] = useState<'existing' | 'invite'>('existing')
  const [pickerSearch, setPickerSearch] = useState('')
  const [pickerQuery, setPickerQuery] = useState('')
  const [pickerUsers, setPickerUsers] = useState<AdminUserListItem[]>([])
  const [pickerLoading, setPickerLoading] = useState(false)
  const [pickerError, setPickerError] = useState<string | null>(null)
  const [selectedUserId, setSelectedUserId] = useState('')
  const [inviteEmail, setInviteEmail] = useState('')
  const [inviteDisplayName, setInviteDisplayName] = useState('')
  const [selectedDeptCode, setSelectedDeptCode] = useState('')
  const [selectedJurCode, setSelectedJurCode] = useState('')
  const [modalSubmitting, setModalSubmitting] = useState(false)
  const [modalError, setModalError] = useState<string | null>(null)

  const [prevInitialView, setPrevInitialView] = useState(initialView)
  if (prevInitialView !== initialView) {
    setPrevInitialView(initialView)
    setViewTab(normalizeViewTab(initialView))
  }

  useEffect(() => {
    if (auth.status !== 'authorized') return
    let active = true
    void fetchAdminOptions()
      .then((opts) => {
        if (!active) return
        setDepartments(opts.departments)
        setJurisdictions(opts.jurisdictions)
        setOptionsError(null)
      })
      .catch((err) => {
        if (!active) return
        setOptionsError(
          err instanceof Error ? err.message : 'Administrator catalog options could not be loaded.',
        )
      })
    return () => {
      active = false
    }
  }, [auth.status])

  const loadDirectory = useCallback(async () => {
    if (auth.status !== 'authorized') return
    setLoading(true)
    setPageError(null)
    try {
      const [sumRes, listRes] = await Promise.all([
        fetchAdminSummary(),
        fetchAdminUsers({
          user_type: viewTab,
          officer_status: viewTab === 'officer' ? officerStatus : 'all',
          department_id: departmentId || undefined,
          jurisdiction_id: jurisdictionId || undefined,
          search: debouncedSearch || undefined,
          limit: PAGE_SIZE,
          offset,
        }),
      ])
      setSummary(sumRes)
      setUsers(listRes.items)
      setTotalUsersCount(listRes.total)
    } catch (err) {
      setPageError(err instanceof Error ? err.message : 'Failed to load people directory.')
    } finally {
      setLoading(false)
    }
  }, [auth.status, debouncedSearch, departmentId, jurisdictionId, officerStatus, offset, viewTab])

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadDirectory()
    }, 0)
    return () => {
      window.clearTimeout(timer)
    }
  }, [loadDirectory])

  // Resolve inspected member for /admin/people/:memberKey directly from directory or backend lookup
  useEffect(() => {
    if (auth.status !== 'authorized' || !selectedMemberKey) {
      const clearTimer = window.setTimeout(() => {
        setMemberLookupLoading(false)
        setInspectedMember(null)
        setMemberLookupError(null)
      }, 0)
      return () => window.clearTimeout(clearTimer)
    }
    const inCurrentPage = users.find((u) => u.user_id === selectedMemberKey)
    if (inCurrentPage) {
      const setTimer = window.setTimeout(() => {
        setMemberLookupLoading(false)
        setInspectedMember(inCurrentPage)
        setMemberLookupError(null)
        setProvDeptId((prev) => prev || inCurrentPage.department_id || departments[0]?.id || '')
        setProvJurId((prev) => prev || inCurrentPage.jurisdiction_id || jurisdictions[0]?.id || '')
      }, 0)
      return () => window.clearTimeout(setTimer)
    }
    let active = true
    const lookupTimer = window.setTimeout(() => {
      if (!active) return
      setMemberLookupLoading(true)
      setMemberLookupError(null)
      void fetchAdminUsers({ limit: 100, offset: 0 })
        .then((res) => {
          if (!active) return
          const found = res.items.find((u) => u.user_id === selectedMemberKey) ?? null
          if (!found) {
            setMemberLookupError(`No registered user matched identifier "${selectedMemberKey}".`)
            setInspectedMember(null)
          } else {
            setInspectedMember(found)
            setProvDeptId((prev) => prev || found.department_id || departments[0]?.id || '')
            setProvJurId((prev) => prev || found.jurisdiction_id || jurisdictions[0]?.id || '')
          }
        })
        .catch((err) => {
          if (!active) return
          setMemberLookupError(
            err instanceof Error ? err.message : 'Unable to load member details.',
          )
        })
        .finally(() => {
          if (active) setMemberLookupLoading(false)
        })
    }, 0)
    return () => {
      active = false
      window.clearTimeout(lookupTimer)
    }
  }, [auth.status, departments, jurisdictions, selectedMemberKey, users])

  // Independent debounced server-side user lookup inside Add Officer dialog (never locked to 20-row page)
  useEffect(() => {
    if (!isModalOpen || modalMode !== 'existing' || auth.status !== 'authorized') return
    let active = true
    const timer = window.setTimeout(() => {
      if (!active) return
      setPickerLoading(true)
      setPickerError(null)
      void fetchAdminUsers({
        search: pickerQuery.trim() || undefined,
        limit: 25,
        offset: 0,
      })
        .then((res) => {
          if (!active) return
          setPickerUsers(res.items)
        })
        .catch((err) => {
          if (!active) return
          setPickerError(
            err instanceof Error ? err.message : 'Unable to search registered users on server.',
          )
        })
        .finally(() => {
          if (active) setPickerLoading(false)
        })
    }, 0)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [auth.status, isModalOpen, modalMode, pickerQuery])

  const selectablePickerUsers = useMemo(() => {
    const merged = new Map<string, AdminUserListItem>()
    for (const u of pickerUsers) merged.set(u.user_id, u)
    if (!pickerQuery.trim()) {
      for (const u of users) {
        if (!merged.has(u.user_id)) merged.set(u.user_id, u)
      }
    }
    return Array.from(merged.values())
  }, [pickerQuery, pickerUsers, users])

  const selectedPickerUser = useMemo(
    () => selectablePickerUsers.find((u) => u.user_id === selectedUserId) ?? null,
    [selectablePickerUsers, selectedUserId],
  )

  const openAddOfficerModal = () => {
    setModalMode('existing')
    setPickerSearch('')
    setPickerQuery('')
    setPickerUsers(users)
    setPickerError(null)
    setSelectedUserId('')
    setInviteEmail('')
    setInviteDisplayName('')
    setSelectedDeptCode(departments[0]?.source_department_id ?? '')
    setSelectedJurCode(jurisdictions[0]?.jurisdiction_code ?? '')
    setModalError(null)
    setIsModalOpen(true)
  }

  const handleAppointSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setModalError(null)
    if (!selectedDeptCode || !selectedJurCode) {
      setModalError('Both department and jurisdiction are required for officer appointments.')
      return
    }

    setModalSubmitting(true)
    try {
      if (modalMode === 'existing') {
        if (!selectedUserId) {
          setModalError('Please search for and select a registered user.')
          return
        }
        const res = await appointExistingOfficer({
          user_id: selectedUserId,
          source_department_id: selectedDeptCode,
          jurisdiction_code: selectedJurCode,
        })
        setBannerMessage(res.message)
      } else {
        if (!inviteEmail.trim()) {
          setModalError('Please enter an email address to invite.')
          return
        }
        const res = await inviteAndAppointOfficer({
          email: inviteEmail.trim(),
          display_name: inviteDisplayName.trim() || undefined,
          source_department_id: selectedDeptCode,
          jurisdiction_code: selectedJurCode,
        })
        setBannerMessage(
          `${res.message} Recipient activates access via the invited password setup link.`,
        )
      }
      setIsModalOpen(false)
      await loadDirectory()
    } catch (err) {
      setModalError(err instanceof Error ? err.message : 'Unable to complete officer appointment.')
    } finally {
      setModalSubmitting(false)
    }
  }

  const getProvisionConsequence = (): string => {
    const deptName =
      departments.find((d) => d.id === provDeptId)?.department_name || 'the selected department'
    const jurName =
      jurisdictions.find((j) => j.id === provJurId)?.name || 'the selected jurisdiction'
    switch (provAction) {
      case 'PROMOTE':
        return `Promotes user to ${provRole.toUpperCase()} in ${deptName} and deactivates lower-tier active assignments in that department while preserving other departments.`
      case 'DEMOTE':
        return `Demotes user to ${provRole.toUpperCase()} in ${deptName} and deactivates all higher-tier active assignments in that department so elevated privileges end cleanly.`
      case 'REVOKE':
        return `Revokes active staff assignment(s) in ${deptName}${provJurId ? ` (${jurName})` : ''}. Does not delete the user account or affect other departments.`
      case 'ASSIGN':
      default:
        return `Assigns ${provRole.toUpperCase()} scope in ${deptName}${provRole === 'officer' ? ` (${jurName})` : ''} and appends an immutable provisioning audit record.`
    }
  }

  const handleRequestProvisionConfirm = (e: React.FormEvent) => {
    e.preventDefault()
    setProvError(null)
    if (!inspectedMember) return
    if (inspectedMember.user_id === auth.userId) {
      setProvError('Administrators cannot modify their own role or escalate privileges.')
      return
    }
    if (!provDeptId) {
      setProvError('Select a target department.')
      return
    }
    if (provAction !== 'REVOKE' && provRole === 'officer' && !provJurId) {
      setProvError('Officer role assignment requires a jurisdiction.')
      return
    }
    if (provReason.trim().length < 3) {
      setProvError('Enter a clear audit reason (minimum 3 characters).')
      return
    }
    setProvConfirmOpen(true)
  }

  const handleConfirmProvision = async () => {
    if (!inspectedMember) return
    setProvBusy(true)
    setProvError(null)
    try {
      const res = await provisionStaffRole({
        target_user_id: inspectedMember.user_id,
        assigned_role: provRole,
        department_id: provDeptId,
        jurisdiction_id: provRole === 'officer' || provJurId ? provJurId || null : null,
        action: provAction,
        reason: provReason.trim(),
      })
      setProvConfirmOpen(false)
      setProvReason('')
      setBannerMessage(
        `Provisioning action ${res.action} completed (${res.new_role}, audit ${res.audit_storage_mode}).`,
      )
      await loadDirectory()
    } catch (err) {
      setProvConfirmOpen(false)
      setProvError(err instanceof Error ? err.message : 'Unable to complete staff provisioning.')
    } finally {
      setProvBusy(false)
    }
  }

  if (auth.status !== 'authorized') {
    return <AdminAuthStateView auth={auth} />
  }

  const columns: DataTableColumn<AdminUserListItem>[] = [
    {
      id: 'name',
      header: 'Name',
      renderCell: (u) => (
        <div className="min-w-[160px]">
          <div className="font-medium text-[var(--ls-ink)]">{u.display_name}</div>
          <div className="text-[11px] text-[var(--ls-muted)]">{u.email}</div>
        </div>
      ),
    },
    {
      id: 'role',
      header: 'Role',
      renderCell: (u) => <StatusBadge label={u.user_type} tone={getRoleBadgeTone(u.user_type)} />,
    },
    {
      id: 'department',
      header: 'Department',
      renderCell: (u) => <span className="text-[var(--ls-ink)]">{u.department_name || '—'}</span>,
    },
    {
      id: 'jurisdiction',
      header: 'Jurisdiction',
      renderCell: (u) => (
        <span className="text-[var(--ls-muted)]">{u.jurisdiction_name || '—'}</span>
      ),
    },
    {
      id: 'status',
      header: 'Status',
      renderCell: (u) => (
        <StatusBadge label={u.status} tone={getStatusBadgeTone(u.status)} />
      ),
    },
  ]

  const totalPages = Math.max(1, Math.ceil(totalUsersCount / PAGE_SIZE))
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1
  const showingFrom = totalUsersCount === 0 ? 0 : offset + 1
  const showingTo = Math.min(offset + PAGE_SIZE, totalUsersCount)

  return (
    <WorkspaceShell
      workspaceLabel="LokSuno Administration"
      navAriaLabel="Administration navigation"
      navItems={getAdminNavItems(activeNavPath)}
      title="People"
      subtitle="Registered users, appointed staff scopes, and verified officer invitations."
      headerAction={
        <Button variant="primary" size="sm" onClick={openAddOfficerModal}>
          + Add Officer
        </Button>
      }
      userLabel={auth.email}
      onSignOut={() => void auth.signOutToLogin()}
      showEmergencyCall={false}
    >
      <div className="space-y-4">
        {bannerMessage && (
          <InlineNotice
            tone="success"
            description={bannerMessage}
            onDismiss={() => setBannerMessage(null)}
          />
        )}

        {(pageError || optionsError) && (
          <InlineNotice tone="danger" description={pageError || optionsError || ''} />
        )}

        {/* Quiet hairline metric summary matching Linear Neutral baseline */}
        <div className="grid grid-cols-1 divide-y divide-[var(--ls-divider)] rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] sm:grid-cols-3 sm:divide-x sm:divide-y-0">
          <div className="px-4 py-3">
            <div className="text-xs font-medium text-[var(--ls-muted)]">Total Users</div>
            <div className="mt-0.5 text-xl font-semibold ls-tabular text-[var(--ls-ink)]">
              {summary.total_users}
            </div>
          </div>
          <div className="px-4 py-3">
            <div className="text-xs font-medium text-[var(--ls-muted)]">Appointed Officers</div>
            <div className="mt-0.5 text-xl font-semibold ls-tabular text-[var(--ls-ink)]">
              {summary.total_officers}
            </div>
          </div>
          <div className="px-4 py-3">
            <div className="text-xs font-medium text-[var(--ls-muted)]">Active Officers</div>
            <div className="mt-0.5 text-xl font-semibold ls-tabular text-[var(--ls-ink)]">
              {summary.active_officers}
            </div>
          </div>
        </div>

        <ContextualSelector
          label="People views"
          mode="segmented"
          value={viewTab}
          onChange={(next) => {
            const normalized = next as PeopleViewTab
            setViewTab(normalized)
            setOffset(0)
            if (normalized !== 'officer') {
              setOfficerStatus('all')
            }
          }}
          options={[
            { value: 'all', label: 'All' },
            { value: 'citizen', label: 'Citizens' },
            { value: 'officer', label: 'Officers' },
            { value: 'admin', label: 'Admins' },
          ]}
        />

        <div className="overflow-hidden rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)]">
          <Toolbar
            leading={
              <SearchInput
                ariaLabel="Search users by name or email"
                placeholder="Search name or email…"
                value={searchInput}
                onChange={(next) => {
                  setSearchInput(next)
                  setOffset(0)
                }}
                onDebouncedChange={(debounced) => {
                  setDebouncedSearch(debounced.trim())
                  setOffset(0)
                }}
                debounceMs={220}
                loading={loading}
                className="min-w-[220px] max-w-sm"
              />
            }
            actions={
              <>
                {viewTab === 'officer' && (
                  <Select
                    aria-label="Filter by officer status"
                    value={officerStatus}
                    onChange={(e) => {
                      setOfficerStatus(e.target.value as OfficerStatusFilter)
                      setOffset(0)
                    }}
                    className="!w-auto min-w-[140px]"
                  >
                    <option value="all">All officer statuses</option>
                    <option value="active">Active officers</option>
                    <option value="inactive">Inactive officers</option>
                  </Select>
                )}

                <Select
                  aria-label="Filter by department"
                  value={departmentId}
                  onChange={(e) => {
                    setDepartmentId(e.target.value)
                    setOffset(0)
                  }}
                  className="sm:!w-auto min-w-[160px]"
                >
                  <option value="">All departments</option>
                  {departments.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.department_name}
                    </option>
                  ))}
                </Select>

                <Select
                  aria-label="Filter by jurisdiction"
                  value={jurisdictionId}
                  onChange={(e) => {
                    setJurisdictionId(e.target.value)
                    setOffset(0)
                  }}
                  className="sm:!w-auto min-w-[150px]"
                >
                  <option value="">All jurisdictions</option>
                  {jurisdictions.map((j) => (
                    <option key={j.id} value={j.id}>
                      {j.name}
                    </option>
                  ))}
                </Select>
              </>
            }
          />

          <div className="p-0">
            {isMobileDirectory ? (
              loading && users.length === 0 ? (
                <p className="p-6 text-center text-xs text-[var(--ls-muted)]">
                  Loading registered directory…
                </p>
              ) : users.length === 0 ? (
                <p className="p-6 text-center text-xs text-[var(--ls-muted)]">
                  No matching registered accounts. Adjust filters or search query.
                </p>
              ) : (
                <ul aria-label="People directory mobile cards" className="divide-y divide-[var(--ls-divider)]">
                  {users.map((u) => (
                    <li key={u.user_id}>
                      <button
                        type="button"
                        onClick={() => navigateSpa(`/admin/people/${encodeURIComponent(u.user_id)}`)}
                        className="flex w-full flex-col gap-1.5 px-4 py-3 text-left transition-colors hover:bg-[var(--ls-hover)]"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-sm font-medium text-[var(--ls-ink)]">{u.display_name}</span>
                          <div className="flex items-center gap-1.5">
                            <StatusBadge label={u.user_type} tone={getRoleBadgeTone(u.user_type)} />
                            <StatusBadge label={u.status} tone={getStatusBadgeTone(u.status)} />
                          </div>
                        </div>
                        <div className="break-all text-xs text-[var(--ls-muted)]">{u.email}</div>
                        <div className="flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-[var(--ls-muted)]">
                          <span>Dept: {u.department_name || '—'}</span>
                          <span>Jurisdiction: {u.jurisdiction_name || '—'}</span>
                        </div>
                      </button>
                    </li>
                  ))}
                </ul>
              )
            ) : (
              <DataTable<AdminUserListItem>
                ariaLabel="People directory"
                columns={columns}
                rows={users}
                getRowKey={(u) => u.user_id}
                selectedRowKey={selectedMemberKey}
                onRowActivate={(u) => navigateSpa(`/admin/people/${encodeURIComponent(u.user_id)}`)}
                loading={loading}
                loadingState={
                  <p className="p-6 text-center text-xs text-[var(--ls-muted)]">
                    Loading registered directory…
                  </p>
                }
                emptyState={
                  <p className="p-6 text-center text-xs text-[var(--ls-muted)]">
                    No matching registered accounts. Adjust filters or search query.
                  </p>
                }
              />
            )}
          </div>
        </div>

        {/* Pagination footer */}
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--ls-muted)]">
          <span>
            Showing {showingFrom}–{showingTo} of {totalUsersCount} (Page {currentPage} of{' '}
            {totalPages})
          </span>
          <div className="flex items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              disabled={offset === 0}
              onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}
            >
              Previous
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={offset + PAGE_SIZE >= totalUsersCount}
              onClick={() => setOffset((o) => o + PAGE_SIZE)}
            >
              Next
            </Button>
          </div>
        </div>
      </div>

      {/* Member Detail & Staff Role Provisioning Drawer (/admin/people/:memberKey) */}
      <Drawer
        open={Boolean(selectedMemberKey)}
        onClose={() => navigateSpa('/admin/people')}
        title={inspectedMember ? inspectedMember.display_name : 'Member Details'}
        description={inspectedMember ? inspectedMember.email : undefined}
        size="md"
      >
        {memberLookupLoading ? (
          <p className="text-xs text-[var(--ls-muted)]">Loading member details…</p>
        ) : memberLookupError ? (
          <InlineNotice tone="danger" description={memberLookupError} />
        ) : inspectedMember ? (
          <div className="space-y-5">
            <div className="grid grid-cols-2 gap-3 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-3 text-xs">
              <div>
                <div className="text-[11px] text-[var(--ls-muted)]">Account Classification</div>
                <div className="mt-1">
                  <StatusBadge
                    label={inspectedMember.user_type}
                    tone={getRoleBadgeTone(inspectedMember.user_type)}
                  />
                </div>
              </div>
              <div>
                <div className="text-[11px] text-[var(--ls-muted)]">Account Status</div>
                <div className="mt-1">
                  <StatusBadge
                    label={inspectedMember.status}
                    tone={getStatusBadgeTone(inspectedMember.status)}
                  />
                </div>
              </div>
              <div>
                <div className="text-[11px] text-[var(--ls-muted)]">Department Scope</div>
                <div className="mt-0.5 font-medium text-[var(--ls-ink)]">
                  {inspectedMember.department_name || 'No staff assignment'}
                </div>
              </div>
              <div>
                <div className="text-[11px] text-[var(--ls-muted)]">Jurisdiction Scope</div>
                <div className="mt-0.5 font-medium text-[var(--ls-ink)]">
                  {inspectedMember.jurisdiction_name || '—'}
                </div>
              </div>
            </div>

            {inspectedMember.user_type === 'Admin' && (
              <InlineNotice
                tone="info"
                description="Platform administrator membership authorizes governance & system setup only. It does not automatically grant operational grievance-case access."
              />
            )}

            {inspectedMember.status === 'Pending' && (
              <InlineNotice
                tone="warning"
                description="Invitation is awaiting Supabase email password activation by the recipient. Direct deletion, resend, or cancellation actions are not supported."
              />
            )}

            <div className="border-t border-[var(--ls-divider)] pt-4">
              <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
                Staff Role Provisioning
              </h3>
              <p className="mt-1 text-xs text-[var(--ls-muted)]">
                Applies audited role transitions (`ASSIGN`, `PROMOTE`, `DEMOTE`, `REVOKE`). Account
                deletion is unsupported and never performed here.
              </p>

              {inspectedMember.user_id === auth.userId ? (
                <div className="mt-3">
                  <InlineNotice
                    tone="warning"
                    description="You cannot modify your own role or escalate privileges from this view."
                  />
                </div>
              ) : (
                <form className="mt-3 space-y-3" onSubmit={handleRequestProvisionConfirm}>
                  <div className="grid grid-cols-2 gap-3">
                    <FormField label="Operation" htmlFor="prov-action">
                      {({ id }) => (
                        <Select
                          id={id}
                          value={provAction}
                          onChange={(e) => setProvAction(e.target.value as ProvisionAction)}
                        >
                          <option value="ASSIGN">Assign</option>
                          <option value="PROMOTE">Promote</option>
                          <option value="DEMOTE">Demote</option>
                          <option value="REVOKE">Revoke scope</option>
                        </Select>
                      )}
                    </FormField>

                    <FormField label="Target Role" htmlFor="prov-role">
                      {({ id }) => (
                        <Select
                          id={id}
                          value={provRole}
                          disabled={provAction === 'REVOKE'}
                          onChange={(e) =>
                            setProvRole(e.target.value as 'officer' | 'supervisor' | 'admin')
                          }
                        >
                          <option value="officer">Officer</option>
                          <option value="supervisor">Supervisor</option>
                          <option value="admin">Staff Admin</option>
                        </Select>
                      )}
                    </FormField>
                  </div>

                  <FormField label="Department" htmlFor="prov-dept" required>
                    {({ id }) => (
                      <Select
                        id={id}
                        value={provDeptId}
                        onChange={(e) => setProvDeptId(e.target.value)}
                        required
                      >
                        <option value="">Select department…</option>
                        {departments.map((d) => (
                          <option key={d.id} value={d.id}>
                            {d.department_name}
                          </option>
                        ))}
                      </Select>
                    )}
                  </FormField>

                  <FormField
                    label={
                      provAction !== 'REVOKE' && provRole === 'officer'
                        ? 'Jurisdiction (Required for Officer)'
                        : 'Jurisdiction (Optional)'
                    }
                    htmlFor="prov-jur"
                  >
                    {({ id }) => (
                      <Select
                        id={id}
                        value={provJurId}
                        onChange={(e) => setProvJurId(e.target.value)}
                      >
                        <option value="">
                          {provAction === 'REVOKE' ? 'All jurisdictions in department' : 'Select…'}
                        </option>
                        {jurisdictions.map((j) => (
                          <option key={j.id} value={j.id}>
                            {j.name}
                          </option>
                        ))}
                      </Select>
                    )}
                  </FormField>

                  <FormField label="Audit Reason" htmlFor="prov-reason" required>
                    {({ id }) => (
                      <Input
                        id={id}
                        value={provReason}
                        onChange={(e) => setProvReason(e.target.value)}
                        placeholder="Document administrative justification (min 3 chars)"
                        required
                      />
                    )}
                  </FormField>

                  {provError && <InlineNotice tone="danger" description={provError} />}

                  <div className="flex justify-end pt-1">
                    <Button
                      type="submit"
                      variant={provAction === 'REVOKE' ? 'danger' : 'primary'}
                      size="sm"
                      disabled={provBusy}
                    >
                      Review Provisioning Change
                    </Button>
                  </div>
                </form>
              )}
            </div>
          </div>
        ) : null}
      </Drawer>

      <ConfirmDialog
        open={provConfirmOpen}
        onClose={() => setProvConfirmOpen(false)}
        onConfirm={() => void handleConfirmProvision()}
        title="Confirm Staff Provisioning Change"
        description={getProvisionConsequence()}
        confirmLabel={provBusy ? 'Applying…' : `Confirm ${provAction}`}
        confirmVariant={provAction === 'REVOKE' ? 'danger' : 'primary'}
        loading={provBusy}
      />

      {/* Appoint / Invite Officer Modal */}
      <ModalDialog
        open={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        title="Appoint Officer"
        description="Assign an existing account or send a Supabase officer activation invite."
        size="md"
      >
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-1.5 rounded-[var(--ls-radius-control)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-1">
            <button
              type="button"
              onClick={() => {
                setModalMode('existing')
                setModalError(null)
              }}
              className={`rounded py-1.5 text-xs font-medium transition-colors ${
                modalMode === 'existing'
                  ? 'bg-[var(--ls-brand-800)] text-white'
                  : 'text-[var(--ls-ink)] hover:bg-[var(--ls-surface)]'
              }`}
            >
              Existing User
            </button>
            <button
              type="button"
              onClick={() => {
                setModalMode('invite')
                setModalError(null)
              }}
              className={`rounded py-1.5 text-xs font-medium transition-colors ${
                modalMode === 'invite'
                  ? 'bg-[var(--ls-brand-800)] text-white'
                  : 'text-[var(--ls-ink)] hover:bg-[var(--ls-surface)]'
              }`}
            >
              Invite by Email
            </button>
          </div>

          <form className="space-y-4" onSubmit={handleAppointSubmit}>
            {modalMode === 'existing' ? (
              <div className="space-y-2.5">
                <FormField label="Filter Eligible Accounts">
                  {() => (
                    <SearchInput
                      ariaLabel="Filter eligible accounts by name or email"
                      placeholder="Type name or email to search across all pages…"
                      value={pickerSearch}
                      onChange={(next) => setPickerSearch(next)}
                      onDebouncedChange={(debounced) => setPickerQuery(debounced)}
                      debounceMs={220}
                      loading={pickerLoading}
                    />
                  )}
                </FormField>

                {pickerError && <InlineNotice tone="danger" description={pickerError} />}
                {!pickerLoading && !pickerError && selectablePickerUsers.length === 0 && (
                  <p className="text-xs text-[var(--ls-muted)]">
                    No registered users matched "{pickerQuery || pickerSearch}".
                  </p>
                )}

                <FormField label="Registered User" htmlFor="select-existing-user" required>
                  {({ id }) => (
                    <Select
                      id={id}
                      value={selectedUserId}
                      onChange={(e) => setSelectedUserId(e.target.value)}
                      required
                    >
                      <option value="">Select a user…</option>
                      {selectablePickerUsers.map((u) => (
                        <option key={u.user_id} value={u.user_id}>
                          {u.display_name} ({u.email})
                        </option>
                      ))}
                    </Select>
                  )}
                </FormField>

                {selectedPickerUser && (
                  <div className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] px-3 py-2 text-xs">
                    <div className="font-medium text-[var(--ls-ink)]">
                      {selectedPickerUser.display_name} ({selectedPickerUser.email})
                    </div>
                    <div className="text-[11px] text-[var(--ls-muted)]">
                      Current type: {selectedPickerUser.user_type}
                      {selectedPickerUser.department_name
                        ? ` · Assigned to ${selectedPickerUser.department_name}`
                        : ' · No active department scope'}
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div className="space-y-3">
                <FormField label="Email Address" htmlFor="invite-email" required>
                  {({ id }) => (
                    <Input
                      id={id}
                      type="email"
                      required
                      value={inviteEmail}
                      onChange={(e) => setInviteEmail(e.target.value)}
                      placeholder="officer@loksuno.gov.in"
                    />
                  )}
                </FormField>
                <FormField label="Display Name (optional)" htmlFor="invite-name">
                  {({ id }) => (
                    <Input
                      id={id}
                      type="text"
                      value={inviteDisplayName}
                      onChange={(e) => setInviteDisplayName(e.target.value)}
                      placeholder="Officer Full Name"
                    />
                  )}
                </FormField>
              </div>
            )}

            <FormField label="Department" htmlFor="officer-department" required>
              {({ id }) => (
                <Select
                  id={id}
                  value={selectedDeptCode}
                  onChange={(e) => setSelectedDeptCode(e.target.value)}
                  required
                >
                  <option value="">Select department…</option>
                  {departments.map((d) => (
                    <option key={d.id} value={d.source_department_id}>
                      {d.department_name}
                    </option>
                  ))}
                </Select>
              )}
            </FormField>

            <FormField label="Jurisdiction (Required)" htmlFor="officer-jurisdiction" required>
              {({ id }) => (
                <Select
                  id={id}
                  value={selectedJurCode}
                  onChange={(e) => setSelectedJurCode(e.target.value)}
                  required
                >
                  <option value="">Select jurisdiction…</option>
                  {jurisdictions.map((j) => (
                    <option key={j.id} value={j.jurisdiction_code}>
                      {j.name}
                    </option>
                  ))}
                </Select>
              )}
            </FormField>

            <div className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] px-3 py-2 text-xs text-[var(--ls-muted)]">
              Final Review: Appoints scoped <strong className="text-[var(--ls-ink)]">Officer</strong>{' '}
              for {selectedDeptCode || 'selected department'} /{' '}
              {selectedJurCode || 'selected jurisdiction'}.
            </div>

            {modalError && <InlineNotice tone="danger" description={modalError} />}

            <div className="flex justify-end gap-2 pt-1">
              <Button variant="secondary" size="sm" onClick={() => setIsModalOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" variant="primary" size="sm" disabled={modalSubmitting}>
                {modalSubmitting ? 'Appointing…' : 'Confirm Appointment'}
              </Button>
            </div>
          </form>
        </div>
      </ModalDialog>
    </WorkspaceShell>
  )
}
