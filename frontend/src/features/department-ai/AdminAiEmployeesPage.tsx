import { useEffect, useMemo, useRef, useState } from 'react'
import { WorkspaceShell } from '../../components/WorkspaceShell'
import {
  Button,
  ConfirmDialog,
  ContextualSelector,
  DataTable,
  InlineNotice,
  StatusBadge,
  type DataTableColumn,
} from '../../components/ui'
import { fetchAdminUsers } from '../../services/adminApi'
import type { AdminUserListItem } from '../../types/admin'
import { AdminAuthStateView } from '../admin/AdminAuthGate'
import { useAdminSessionGate } from '../admin/useAdminSessionGate'
import { getAdminNavItems } from '../admin/adminNav'
import { navigateSpa } from '../ai-support/tourEngine'
import {
  DepartmentAiValidationError,
  completeDepartmentMailboxOAuthCallback,
  createAiTemplate,
  createAiTemplateVersion,
  fetchAdminAiCatalog,
  fetchAiTemplates,
  fetchDepartmentAiEmployees,
  fetchDepartmentAiRevisions,
  publishDepartmentAiEmployee,
  rollbackEmployeeRevision,
  saveDepartmentAiDraft,
  setEmployeeLifecycle,
  validateDepartmentAiDraft,
} from './api'
import {
  PENDING_GMAIL_OAUTH_STORAGE_KEY,
  applyTemplateToDraft,
  buildEmptyDraftForDepartment,
  getDefaultGmailOAuthRedirectUri,
  recordToDraft,
} from './adminAiDraftHelpers'
import { AdminEmployeeEditorSections } from './components/AdminEmployeeEditorSections'
import { ValidationBanner } from './components/ValidationBanner'
import {
  filterSectionsByQuery,
  normalizeDepartmentSection,
  normalizeEmployeeStudioSection,
  type DepartmentAiSectionId,
  type DepartmentSectionKey,
} from './components/sections'
import type {
  AdminAiCatalogResponse,
  AgentTemplateSummary,
  DepartmentAgentRecord,
  DepartmentAgentRevisionRecord,
  DepartmentEmployeeDraftInput,
  DepartmentReferenceOption,
  DraftValidationPreviewResponse,
  OAuthCallbackResponse,
  ValidationIssue,
} from './types'

interface PendingGmailOAuthMeta {
  state?: string
  departmentId?: string | null
  redirectUri?: string | null
}

// Share one in-flight OAuth callback exchange across React StrictMode dev remounts.
const gmailOAuthCallbackCache = new Map<string, Promise<OAuthCallbackResponse>>()

export interface AdminAiEmployeesPageProps {
  departmentKey?: string | null
  initialSection?: string | null
  employeeStudioMode?: boolean
  activeNavPath?: string
}

export function AdminAiEmployeesPage({
  departmentKey = null,
  initialSection = null,
  employeeStudioMode = false,
  activeNavPath = '/admin/departments',
}: AdminAiEmployeesPageProps = {}) {
  const auth = useAdminSessionGate()

  const [catalog, setCatalog] = useState<AdminAiCatalogResponse | null>(null)
  const [templates, setTemplates] = useState<AgentTemplateSummary[]>([])
  const [employees, setEmployees] = useState<DepartmentAgentRecord[]>([])
  const [selectedDeptId, setSelectedDeptId] = useState<string | null>(null)
  const [draft, setDraftState] = useState<DepartmentEmployeeDraftInput | null>(null)
  const [baselineDraft, setBaselineDraft] = useState<DepartmentEmployeeDraftInput | null>(null)
  const [revisions, setRevisions] = useState<DepartmentAgentRevisionRecord[]>([])

  const [deptSection, setDeptSection] = useState<DepartmentSectionKey>(() => {
    if (employeeStudioMode || !departmentKey) return 'employee'
    return normalizeDepartmentSection(initialSection)
  })
  const [sectionQuery, setSectionQuery] = useState('')
  const [activeSection, setActiveSection] = useState<DepartmentAiSectionId>(() => {
    if (employeeStudioMode && initialSection) {
      return normalizeEmployeeStudioSection(initialSection)
    }
    return 'identity'
  })
  const routeSyncKey = `${departmentKey ?? ''}|${employeeStudioMode ? '1' : '0'}|${initialSection ?? ''}`
  const [prevRouteSyncKey, setPrevRouteSyncKey] = useState(routeSyncKey)
  if (prevRouteSyncKey !== routeSyncKey) {
    setPrevRouteSyncKey(routeSyncKey)
    if (employeeStudioMode || !departmentKey) {
      setDeptSection('employee')
      if (initialSection) {
        setActiveSection(normalizeEmployeeStudioSection(initialSection))
      }
    } else if (initialSection) {
      setDeptSection(normalizeDepartmentSection(initialSection))
    }
  }
  const [preview, setPreview] = useState<DraftValidationPreviewResponse | null>(null)
  const [publishNote, setPublishNote] = useState('')

  // Department Members sub-view state
  const [deptMembers, setDeptMembers] = useState<AdminUserListItem[]>([])
  const [membersLoading, setMembersLoading] = useState(false)
  const [membersError, setMembersError] = useState<string | null>(null)

  const [isLoadingData, setIsLoadingData] = useState(false)
  const [isValidating, setIsValidating] = useState(false)
  const [isSaving, setIsSaving] = useState(false)
  const [isPublishing, setIsPublishing] = useState(false)
  const [isTogglingLifecycle, setIsTogglingLifecycle] = useState(false)
  const [rollingBackId, setRollingBackId] = useState<string | null>(null)
  const [showTemplateCreator, setShowTemplateCreator] = useState(false)
  const [templateKeyInput, setTemplateKeyInput] = useState('')
  const [templateNameInput, setTemplateNameInput] = useState('')
  const [templateDescInput, setTemplateDescInput] = useState('')

  const [statusBanner, setStatusBanner] = useState<string | null>(null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [validationIssues, setValidationIssues] = useState<ValidationIssue[]>([])
  const [mailboxRefreshKey, setMailboxRefreshKey] = useState(0)

  // Dirty-state navigation guard + monotonic department switch token
  const [pendingNavAction, setPendingNavAction] = useState<(() => void) | null>(null)
  const deptSwitchSeqRef = useRef(0)

  const isDirty = useMemo(() => {
    if (!draft || !baselineDraft) return false
    return JSON.stringify(draft) !== JSON.stringify(baselineDraft)
  }, [baselineDraft, draft])

  const updateDraft = (next: DepartmentEmployeeDraftInput) => {
    setDraftState(next)
    setPreview(null)
  }

  useEffect(() => {
    if (!isDirty || typeof window === 'undefined') return
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault()
      e.returnValue = ''
    }
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => window.removeEventListener('beforeunload', onBeforeUnload)
  }, [isDirty])

  useEffect(() => {
    if (auth.status !== 'authorized') return
    let active = true
    const load = async () => {
      setIsLoadingData(true)
      setErrorMessage(null)
      try {
        const [cat, tmpl, emps] = await Promise.all([
          fetchAdminAiCatalog(),
          fetchAiTemplates(),
          fetchDepartmentAiEmployees(),
        ])
        if (!active) return
        setCatalog(cat)
        setTemplates(tmpl)
        setEmployees(emps)

        let resolvedEmployees = emps
        const matchedDept = departmentKey
          ? cat.departments.find(
              (d) =>
                d.id === departmentKey ||
                d.source_department_id.toLowerCase() === departmentKey.toLowerCase(),
            )
          : null
        let targetDeptId =
          matchedDept?.id || emps[0]?.department_id || cat.departments[0]?.id || null

        if (typeof window !== 'undefined' && window.location.pathname.includes('/gmail/callback')) {
          const search = new URLSearchParams(window.location.search)
          const oauthCode = search.get('code')?.trim() || ''
          const oauthState = search.get('state')?.trim() || ''
          const oauthError = search.get('error')?.trim() || ''
          const oauthErrorDesc = search.get('error_description')?.trim() || ''

          let pendingMeta: PendingGmailOAuthMeta | null = null
          try {
            const rawPending = window.sessionStorage.getItem(PENDING_GMAIL_OAUTH_STORAGE_KEY)
            if (rawPending) {
              pendingMeta = JSON.parse(rawPending) as PendingGmailOAuthMeta
            }
          } catch {
            pendingMeta = null
          }

          if (pendingMeta?.departmentId) {
            targetDeptId = pendingMeta.departmentId
          }

          if (oauthError) {
            setDeptSection('integrations')
            setActiveSection('connectors')
            setErrorMessage(
              oauthErrorDesc
                ? `Google Gmail authorization failed: ${oauthErrorDesc}`
                : `Google Gmail authorization cancelled or denied (${oauthError}).`,
            )
            try {
              window.sessionStorage.removeItem(PENDING_GMAIL_OAUTH_STORAGE_KEY)
            } catch {
              // Ignore storage errors
            }
            window.history.replaceState({}, '', '/admin/ai-employees')
          } else if (oauthCode && oauthState) {
            const redirectUri =
              (pendingMeta?.state === oauthState ? pendingMeta.redirectUri : null) ||
              getDefaultGmailOAuthRedirectUri() ||
              null
            const cacheKey = `${oauthState}:${oauthCode}`
            let pendingCall = gmailOAuthCallbackCache.get(cacheKey)
            if (!pendingCall) {
              pendingCall = completeDepartmentMailboxOAuthCallback({
                state: oauthState,
                code: oauthCode,
                redirect_uri: redirectUri,
              })
              gmailOAuthCallbackCache.set(cacheKey, pendingCall)
            }
            try {
              const cbRes = await pendingCall
              if (!active) return
              targetDeptId = cbRes.mailbox.department_id
              setDeptSection('integrations')
              setActiveSection('connectors')
              setMailboxRefreshKey((k) => k + 1)
              setStatusBanner(
                cbRes.watch_activated
                  ? `Connected Gmail mailbox ${cbRes.mailbox.email_address ?? ''} with active push watch.`
                  : `Connected Gmail mailbox ${cbRes.mailbox.email_address ?? ''}.`,
              )
              resolvedEmployees = await fetchDepartmentAiEmployees()
              if (!active) return
              setEmployees(resolvedEmployees)
            } catch (cbErr) {
              if (!active) return
              setDeptSection('integrations')
              setActiveSection('connectors')
              setErrorMessage(
                cbErr instanceof Error ? cbErr.message : 'Automatic Gmail OAuth completion failed.',
              )
            } finally {
              try {
                window.sessionStorage.removeItem(PENDING_GMAIL_OAUTH_STORAGE_KEY)
              } catch {
                // Ignore storage errors
              }
              if (active) {
                window.history.replaceState({}, '', '/admin/ai-employees')
              }
            }
          }
        }

        if (targetDeptId) {
          setSelectedDeptId(targetDeptId)
          const existing = resolvedEmployees.find((e) => e.department_id === targetDeptId)
          if (existing) {
            const initialDraft = recordToDraft(existing)
            setDraftState(initialDraft)
            setBaselineDraft(initialDraft)
            const revList = await fetchDepartmentAiRevisions(targetDeptId)
            if (active) setRevisions(revList)
          } else {
            const deptRef = cat.departments.find((d) => d.id === targetDeptId)
            if (deptRef) {
              const initialDraft = buildEmptyDraftForDepartment(deptRef, cat)
              setDraftState(initialDraft)
              setBaselineDraft(initialDraft)
            }
            setRevisions([])
          }
        }
      } catch (loadErr) {
        if (!active) return
        setErrorMessage(
          loadErr instanceof Error ? loadErr.message : 'Unable to load department workspace.',
        )
      } finally {
        if (active) setIsLoadingData(false)
      }
    }
    void load()
    return () => {
      active = false
    }
  }, [auth.status, departmentKey])

  const employeeMap = useMemo(
    () => new Map(employees.map((e) => [e.department_id, e])),
    [employees],
  )

  const selectedDept = useMemo(
    () => catalog?.departments.find((d) => d.id === selectedDeptId) ?? null,
    [catalog, selectedDeptId],
  )

  const selectedPersistedEmployee = useMemo(
    () => (selectedDeptId ? employeeMap.get(selectedDeptId) ?? null : null),
    [employeeMap, selectedDeptId],
  )

  const departmentJurisdictions = useMemo(() => {
    if (!catalog || !selectedDept) return []
    const allowed = new Set(selectedDept.jurisdiction_ids)
    return catalog.jurisdictions.filter((j) => allowed.has(j.id))
  }, [catalog, selectedDept])

  const departmentCategories = useMemo(() => {
    if (!catalog || !selectedDept) return []
    return catalog.category_policies.filter((c) => c.responsible_department_id === selectedDept.id)
  }, [catalog, selectedDept])

  const filteredSections = useMemo(
    () => filterSectionsByQuery(sectionQuery),
    [sectionQuery],
  )

  // Load department-scoped members when Members view is active
  useEffect(() => {
    if (auth.status !== 'authorized' || !selectedDept || deptSection !== 'members') return
    let active = true
    const timer = window.setTimeout(() => {
      if (!active) return
      setMembersLoading(true)
      setMembersError(null)
      void fetchAdminUsers({ department_id: selectedDept.id, limit: 50, offset: 0 })
        .then((res) => {
          if (!active) return
          setDeptMembers(res.items)
        })
        .catch((err) => {
          if (!active) return
          setMembersError(
            err instanceof Error ? err.message : 'Unable to load department members.',
          )
        })
        .finally(() => {
          if (active) setMembersLoading(false)
        })
    }, 0)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [auth.status, deptSection, selectedDept])

  const guardDirtyNavigation = (action: () => void) => {
    if (isDirty) {
      setPendingNavAction(() => action)
      return
    }
    action()
  }

  const executeSelectDepartment = async (dept: DepartmentReferenceOption) => {
    const reqToken = ++deptSwitchSeqRef.current
    setSelectedDeptId(dept.id)
    setPreview(null)
    setErrorMessage(null)
    setValidationIssues([])
    setStatusBanner(null)
    const existing = employeeMap.get(dept.id)
    if (existing) {
      const nextDraft = recordToDraft(existing)
      setDraftState(nextDraft)
      setBaselineDraft(nextDraft)
      try {
        const revs = await fetchDepartmentAiRevisions(dept.id)
        if (deptSwitchSeqRef.current === reqToken) {
          setRevisions(revs)
        }
      } catch {
        if (deptSwitchSeqRef.current === reqToken) {
          setRevisions([])
        }
      }
    } else if (catalog) {
      const nextDraft = buildEmptyDraftForDepartment(dept, catalog)
      setDraftState(nextDraft)
      setBaselineDraft(nextDraft)
      setRevisions([])
    }
  }

  const handleSelectDepartment = (dept: DepartmentReferenceOption) => {
    if (dept.id === selectedDeptId) return
    guardDirtyNavigation(() => {
      void executeSelectDepartment(dept)
    })
  }

  const handleApplyTemplate = (templateId: string) => {
    if (!draft) return
    const tmpl = templates.find((t) => t.id === templateId)
    if (!tmpl?.latest_version) return
    updateDraft(applyTemplateToDraft(draft, tmpl))
    setStatusBanner(
      `Applied template "${tmpl.display_name}" v${tmpl.latest_version.version_number} to draft.`,
    )
  }

  const handleSaveCurrentAsTemplate = async () => {
    if (!draft) return
    setErrorMessage(null)
    setValidationIssues([])
    try {
      const created = await createAiTemplate({
        template_key: templateKeyInput.trim().toLowerCase(),
        display_name: templateNameInput.trim(),
        description: templateDescInput.trim(),
        category_scope: [],
        initial_version: {
          default_purpose: draft.purpose,
          default_instructions: draft.instructions,
          default_provider: draft.model_provider,
          default_model: draft.model_name,
          default_capabilities: draft.enabled_capabilities,
          default_tool_grants: draft.tool_grants,
          default_operational_limits: draft.operational_limits,
          default_escalation_policy: draft.escalation_policy,
        },
      })
      setTemplates((prev) => [...prev, created])
      const updated = {
        ...draft,
        template_id: created.id,
        template_version_id: created.latest_version?.id ?? null,
      }
      setDraftState(updated)
      setBaselineDraft(updated)
      setShowTemplateCreator(false)
      setTemplateKeyInput('')
      setTemplateNameInput('')
      setTemplateDescInput('')
      setStatusBanner(`Created reusable template "${created.display_name}".`)
    } catch (err) {
      if (err instanceof DepartmentAiValidationError) {
        setErrorMessage(err.message)
        setValidationIssues(err.issues)
      } else {
        setErrorMessage(err instanceof Error ? err.message : 'Failed to create template.')
      }
    }
  }

  const handleSaveNewTemplateVersion = async () => {
    if (!draft || !draft.template_id) return
    setErrorMessage(null)
    setValidationIssues([])
    try {
      const nextVer = await createAiTemplateVersion(draft.template_id, {
        default_purpose: draft.purpose,
        default_instructions: draft.instructions,
        default_provider: draft.model_provider,
        default_model: draft.model_name,
        default_capabilities: draft.enabled_capabilities,
        default_tool_grants: draft.tool_grants,
        default_operational_limits: draft.operational_limits,
        default_escalation_policy: draft.escalation_policy,
      })
      setTemplates((prev) =>
        prev.map((t) => (t.id === draft.template_id ? { ...t, latest_version: nextVer } : t)),
      )
      setDraftState({ ...draft, template_version_id: nextVer.id })
      setStatusBanner(`Published template version v${nextVer.version_number}.`)
    } catch (err) {
      if (err instanceof DepartmentAiValidationError) {
        setErrorMessage(err.message)
        setValidationIssues(err.issues)
      } else {
        setErrorMessage(
          err instanceof Error ? err.message : 'Failed to create new template version.',
        )
      }
    }
  }

  const handleValidatePreview = async () => {
    if (!draft) return
    const targetDeptId = draft.department_id
    const seq = deptSwitchSeqRef.current
    setIsValidating(true)
    setErrorMessage(null)
    setValidationIssues([])
    try {
      const res = await validateDepartmentAiDraft(draft)
      if (deptSwitchSeqRef.current !== seq || selectedDeptId !== targetDeptId) return
      setPreview(res)
      if (!res.valid) {
        setValidationIssues(res.errors)
        setErrorMessage('Draft configuration has validation errors.')
      } else {
        setStatusBanner('Draft validated cleanly. Ready to save or publish.')
      }
    } catch (err) {
      if (err instanceof DepartmentAiValidationError) {
        setErrorMessage(err.message)
        setValidationIssues(err.issues)
      } else {
        setErrorMessage(err instanceof Error ? err.message : 'Validation failed.')
      }
    } finally {
      setIsValidating(false)
    }
  }

  const handleSaveDraft = async () => {
    if (!draft) return
    const targetDeptId = draft.department_id
    setIsSaving(true)
    setErrorMessage(null)
    setValidationIssues([])
    setStatusBanner(null)
    try {
      const saved = await saveDepartmentAiDraft(targetDeptId, {
        ...draft,
        expected_draft_version: selectedPersistedEmployee?.draft_version ?? null,
      })
      setEmployees((prev) => {
        const filtered = prev.filter((e) => e.department_id !== saved.department_id)
        return [saved, ...filtered]
      })
      const savedDraft = recordToDraft(saved)
      setDraftState(savedDraft)
      setBaselineDraft(savedDraft)
      setStatusBanner(
        `Saved draft v${saved.draft_version} for ${saved.department_name}. Published revision was not altered.`,
      )
      const valRes = await validateDepartmentAiDraft(savedDraft)
      setPreview(valRes)
    } catch (err) {
      if (err instanceof DepartmentAiValidationError) {
        setErrorMessage(err.message)
        setValidationIssues(err.issues)
      } else {
        setErrorMessage(err instanceof Error ? err.message : 'Failed to save draft.')
      }
    } finally {
      setIsSaving(false)
    }
  }

  const handlePublish = async () => {
    if (!draft) return
    setIsPublishing(true)
    setErrorMessage(null)
    setValidationIssues([])
    setStatusBanner(null)
    try {
      const saved = await saveDepartmentAiDraft(draft.department_id, {
        ...draft,
        expected_draft_version: selectedPersistedEmployee?.draft_version ?? null,
      })
      const pub = await publishDepartmentAiEmployee(
        draft.department_id,
        publishNote,
        saved.draft_version,
      )
      setEmployees((prev) => {
        const filtered = prev.filter((e) => e.department_id !== pub.employee.department_id)
        return [pub.employee, ...filtered]
      })
      const publishedDraft = recordToDraft(pub.employee)
      setDraftState(publishedDraft)
      setBaselineDraft(publishedDraft)
      setPublishNote('')
      const revList = await fetchDepartmentAiRevisions(pub.employee.department_id)
      setRevisions(revList)
      setStatusBanner(
        `Published immutable revision v${pub.published_revision.revision_number} for ${saved.department_name}.`,
      )
    } catch (err) {
      if (err instanceof DepartmentAiValidationError) {
        setErrorMessage(err.message)
        setValidationIssues(err.issues)
      } else {
        setErrorMessage(err instanceof Error ? err.message : 'Failed to publish revision.')
      }
    } finally {
      setIsPublishing(false)
    }
  }

  const reloadCatalogAndEmployees = async () => {
    try {
      const [cat, empList] = await Promise.all([
        fetchAdminAiCatalog(),
        fetchDepartmentAiEmployees(),
      ])
      setCatalog(cat)
      setEmployees(empList)
      if (!selectedDeptId && cat.departments.length > 0) {
        setSelectedDeptId(cat.departments[0].id)
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : 'Unable to refresh department catalog.')
    }
  }

  const handleToggleLifecycle = async () => {
    if (!selectedDept || !selectedPersistedEmployee) return
    const nextAction = selectedPersistedEmployee.status === 'paused' ? 'resume' : 'pause'
    setIsTogglingLifecycle(true)
    setErrorMessage(null)
    setStatusBanner(null)
    try {
      const updated = await setEmployeeLifecycle(selectedDept.id, {
        action: nextAction,
        reason:
          nextAction === 'pause'
            ? 'Paused by platform administrator'
            : 'Resumed by platform administrator',
        expected_draft_version: selectedPersistedEmployee.draft_version,
      })
      setEmployees((prev) => {
        const filtered = prev.filter((e) => e.department_id !== updated.department_id)
        return [updated, ...filtered]
      })
      const nextDraft = recordToDraft(updated)
      setDraftState(nextDraft)
      setBaselineDraft(nextDraft)
      setStatusBanner(
        nextAction === 'pause'
          ? `Paused ${updated.employee_name}. New automatic dispatch is suspended while running jobs finish on pinned revisions.`
          : `Resumed ${updated.employee_name} to active status.`,
      )
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : 'Failed to change employee lifecycle.')
    } finally {
      setIsTogglingLifecycle(false)
    }
  }

  const handleRollbackRevision = async (revisionId: string) => {
    if (!selectedDept || !selectedPersistedEmployee) return
    setRollingBackId(revisionId)
    setErrorMessage(null)
    setStatusBanner(null)
    try {
      const updated = await rollbackEmployeeRevision(selectedDept.id, {
        target_revision_id: revisionId,
        note: 'Rolled back via Platform Admin Console',
        expected_draft_version: selectedPersistedEmployee.draft_version,
      })
      setEmployees((prev) => {
        const filtered = prev.filter((e) => e.department_id !== updated.department_id)
        return [updated, ...filtered]
      })
      const rolledDraft = recordToDraft(updated)
      setDraftState(rolledDraft)
      setBaselineDraft(rolledDraft)
      const revList = await fetchDepartmentAiRevisions(selectedDept.id)
      setRevisions(revList)
      setStatusBanner(
        `Rolled back active published configuration of ${updated.department_name} to selected immutable revision (draft v${updated.draft_version}).`,
      )
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : 'Failed to roll back revision.')
    } finally {
      setRollingBackId(null)
    }
  }

  const selectedProviderMeta = useMemo(() => {
    if (!catalog || !draft) return undefined
    return catalog.providers.find((p) => p.provider_id === draft.model_provider)
  }, [catalog, draft])

  if (auth.status !== 'authorized') {
    return <AdminAuthStateView auth={auth} />
  }

  const memberColumns: DataTableColumn<AdminUserListItem>[] = [
    {
      id: 'name',
      header: 'Member',
      renderCell: (u) => (
        <div>
          <div className="font-medium text-[var(--ls-ink)]">{u.display_name}</div>
          <div className="text-[11px] text-[var(--ls-muted)]">{u.email}</div>
        </div>
      ),
    },
    {
      id: 'role',
      header: 'Role',
      renderCell: (u) => <StatusBadge label={u.user_type} tone="info" />,
    },
    {
      id: 'jurisdiction',
      header: 'Jurisdiction',
      renderCell: (u) => <span className="text-[var(--ls-muted)]">{u.jurisdiction_name || '—'}</span>,
    },
    {
      id: 'status',
      header: 'Status',
      renderCell: (u) => (
        <StatusBadge label={u.status} tone={u.status === 'Active' ? 'success' : 'warning'} />
      ),
    },
  ]

  // Map high-level Department section (Knowledge, Integrations, Settings) to underlying sections cleanly
  const effectiveEditorSection: DepartmentAiSectionId =
    deptSection === 'knowledge'
      ? 'knowledge'
      : deptSection === 'integrations'
        ? 'connectors'
        : deptSection === 'settings'
          ? 'departments'
          : activeSection

  return (
    <WorkspaceShell
      workspaceLabel="LokSuno Administration"
      navAriaLabel="Administration navigation"
      navItems={getAdminNavItems(activeNavPath)}
      title={selectedDept ? selectedDept.department_name : 'Department AI Studio'}
      subtitle={
        selectedDept
          ? `${selectedDept.source_department_id} · ${departmentJurisdictions.length} jurisdiction(s)`
          : 'Configure per-department AI employee identity, tools, knowledge, integrations, and immutable revisions.'
      }
      headerAction={
        <div className="flex flex-wrap items-center gap-2">
          {departmentKey && (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => guardDirtyNavigation(() => navigateSpa('/admin/departments'))}
            >
              All departments
            </Button>
          )}
          {selectedPersistedEmployee?.active_published_revision ? (
            <Button
              variant={selectedPersistedEmployee.status === 'paused' ? 'primary' : 'secondary'}
              size="sm"
              onClick={() => void handleToggleLifecycle()}
              disabled={isTogglingLifecycle}
            >
              {isTogglingLifecycle
                ? 'Updating…'
                : selectedPersistedEmployee.status === 'paused'
                  ? 'Resume Employee'
                  : 'Pause Employee'}
            </Button>
          ) : null}
        </div>
      }
      userLabel={auth.email}
      onSignOut={() =>
        guardDirtyNavigation(() => {
          void auth.signOutToLogin()
        })
      }
      showEmergencyCall={false}
    >
      <div className="space-y-4">
        {statusBanner ? <InlineNotice tone="success" description={statusBanner} /> : null}

        {isDirty ? (
          <InlineNotice
            tone="warning"
            description="You have unsaved AI employee draft changes. Save draft or discard before switching departments."
          />
        ) : null}

        <ValidationBanner
          errorMessage={errorMessage}
          issues={validationIssues}
        />

        {isLoadingData ? (
          <div className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-8 text-center text-sm text-[var(--ls-muted)]">
            Loading department catalog and AI configuration…
          </div>
        ) : catalog ? (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            {/* Department switcher sidebar on legacy /admin/ai-employees (hidden in dedicated /admin/departments/:key deep-link when unnecessary) */}
            {!departmentKey ? (
              <aside className="space-y-3 lg:col-span-3">
                <div className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-3">
                  <div className="mb-2 flex items-center justify-between">
                    <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--ls-muted)]">
                      Departments ({catalog.departments.length})
                    </h2>
                  </div>
                  <div className="max-h-72 space-y-1 overflow-y-auto pr-1">
                    {catalog.departments.map((dept) => {
                      const emp = employeeMap.get(dept.id)
                      const isSel = dept.id === selectedDeptId
                      return (
                        <button
                          key={dept.id}
                          type="button"
                          onClick={() => handleSelectDepartment(dept)}
                          className={`w-full rounded-[var(--ls-radius-control)] border px-2.5 py-2 text-left transition-colors ${
                            isSel
                              ? 'border-[var(--ls-brand-800)] bg-[var(--ls-brand-50)]'
                              : 'border-transparent hover:bg-[var(--ls-hover)]'
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="truncate text-xs font-medium text-[var(--ls-ink)]">
                              {dept.department_name}
                            </span>
                            <StatusBadge
                              label={
                                emp?.active_published_revision
                                  ? `Rev v${emp.active_published_revision.revision_number}`
                                  : emp
                                    ? 'Draft'
                                    : 'Unconfigured'
                              }
                              tone={
                                emp?.active_published_revision
                                  ? 'success'
                                  : emp
                                    ? 'info'
                                    : 'neutral'
                              }
                            />
                          </div>
                        </button>
                      )
                    })}
                  </div>
                </div>
              </aside>
            ) : null}

            <div className={`min-w-0 space-y-4 ${departmentKey ? 'lg:col-span-12' : 'lg:col-span-9'}`}>
              {selectedDept && !employeeStudioMode ? (
                <ContextualSelector
                  label="Department workspace sections"
                  mode="segmented"
                  value={deptSection}
                  onChange={(next) => {
                    const sec = next as DepartmentSectionKey
                    setDeptSection(sec)
                    if (departmentKey) {
                      navigateSpa(
                        `/admin/departments/${encodeURIComponent(departmentKey)}?section=${sec}`,
                      )
                    }
                  }}
                  options={[
                    { value: 'overview', label: 'Overview' },
                    { value: 'members', label: 'Members' },
                    { value: 'employee', label: 'AI employee' },
                    { value: 'knowledge', label: 'Knowledge' },
                    { value: 'integrations', label: 'Integrations' },
                    { value: 'settings', label: 'Department settings' },
                  ]}
                />
              ) : null}

              {selectedDept && deptSection === 'overview' ? (
                <div className="space-y-4">
                  <div className="grid grid-cols-1 gap-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4 sm:grid-cols-3">
                    <div>
                      <div className="text-[11px] font-medium text-[var(--ls-muted)]">Code</div>
                      <div className="mt-0.5 font-mono text-sm font-medium text-[var(--ls-ink)]">
                        {selectedDept.source_department_id}
                      </div>
                    </div>
                    <div>
                      <div className="text-[11px] font-medium text-[var(--ls-muted)]">
                        Jurisdiction Coverage
                      </div>
                      <div className="mt-0.5 text-sm font-medium text-[var(--ls-ink)]">
                        {departmentJurisdictions.length} mapped jurisdiction(s)
                      </div>
                    </div>
                    <div>
                      <div className="text-[11px] font-medium text-[var(--ls-muted)]">
                        AI Employee State
                      </div>
                      <div className="mt-1">
                        <StatusBadge
                          label={
                            selectedPersistedEmployee?.active_published_revision
                              ? `Published v${selectedPersistedEmployee.active_published_revision.revision_number} (${selectedPersistedEmployee.status})`
                              : selectedPersistedEmployee
                                ? `Draft v${selectedPersistedEmployee.draft_version}`
                                : 'Setup required'
                          }
                          tone={
                            selectedPersistedEmployee?.active_published_revision
                              ? 'success'
                              : selectedPersistedEmployee
                                ? 'info'
                                : 'neutral'
                          }
                        />
                      </div>
                    </div>
                  </div>

                  <section className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4 text-xs">
                    <h2 className="text-sm font-semibold text-[var(--ls-ink)]">
                      Service Scope &amp; Category Policies ({departmentCategories.length})
                    </h2>
                    <p className="mt-1 text-[var(--ls-muted)]">
                      {selectedDept.service_scope || 'No service scope description recorded.'}
                    </p>
                    {departmentCategories.length > 0 ? (
                      <div className="mt-3 divide-y divide-[var(--ls-divider)] border-t border-[var(--ls-divider)]">
                        {departmentCategories.map((c) => (
                          <div key={c.category_id} className="flex items-center justify-between py-2">
                            <span>
                              <strong>{c.category_name}</strong>{' '}
                              <code className="font-mono text-[11px] text-[var(--ls-muted)]">
                                {c.category_id}
                              </code>
                            </span>
                            <div className="flex gap-1.5">
                              {c.sensitive && <StatusBadge label="Sensitive" tone="warning" />}
                              <StatusBadge
                                label={
                                  c.auto_resolution_allowed ? 'Auto-propose' : 'Human review'
                                }
                                tone="neutral"
                              />
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : null}
                    <div className="mt-4 flex justify-end">
                      <Button
                        variant="primary"
                        size="sm"
                        onClick={() => setDeptSection('employee')}
                      >
                        Configure AI employee
                      </Button>
                    </div>
                  </section>
                </div>
              ) : null}

              {selectedDept && deptSection === 'members' ? (
                <section className="space-y-3 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h2 className="text-sm font-semibold text-[var(--ls-ink)]">
                        Assigned Department Staff ({deptMembers.length})
                      </h2>
                      <p className="text-xs text-[var(--ls-muted)]">
                        Select any member to inspect scopes or manage role provisioning in People.
                      </p>
                    </div>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => navigateSpa('/admin/people')}
                    >
                      Open People Directory
                    </Button>
                  </div>
                  {membersError && <InlineNotice tone="danger" description={membersError} />}
                  <DataTable<AdminUserListItem>
                    ariaLabel="Department staff members"
                    columns={memberColumns}
                    rows={deptMembers}
                    getRowKey={(m) => m.user_id}
                    loading={membersLoading}
                    onRowActivate={(m) =>
                      navigateSpa(`/admin/people/${encodeURIComponent(m.user_id)}`)
                    }
                    emptyState={
                      <p className="p-4 text-center text-xs text-[var(--ls-muted)]">
                        No active staff assigned to this department yet.
                      </p>
                    }
                  />
                </section>
              ) : null}

              {selectedDept && draft && deptSection !== 'overview' && deptSection !== 'members' ? (
                <>
                  {deptSection === 'employee' ? (
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] px-4 py-3">
                      <div className="flex flex-wrap items-center gap-1.5">
                        {filteredSections.map((sec) => (
                          <button
                            key={sec.id}
                            type="button"
                            onClick={() => setActiveSection(sec.id)}
                            className={`rounded-[var(--ls-radius-control)] border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                              activeSection === sec.id
                                ? 'border-[var(--ls-brand-800)] bg-[var(--ls-brand-800)] text-white'
                                : 'border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] text-[var(--ls-ink-secondary)] hover:bg-[var(--ls-hover)]'
                            }`}
                          >
                            {sec.label}
                          </button>
                        ))}
                      </div>

                      <div className="flex flex-wrap items-center gap-2">
                        <input
                          type="search"
                          aria-label="Filter studio sections"
                          placeholder="Filter sections…"
                          value={sectionQuery}
                          onChange={(e) => setSectionQuery(e.target.value)}
                          className="w-36 rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-2.5 py-1 text-xs"
                        />
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => void handleValidatePreview()}
                          disabled={isValidating}
                        >
                          {isValidating ? 'Validating…' : 'Validate & Preview'}
                        </Button>
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => void handleSaveDraft()}
                          disabled={isSaving}
                        >
                          {isSaving ? 'Saving…' : 'Save Draft'}
                        </Button>
                        {activeSection !== 'versions' && activeSection !== 'preview' ? (
                          <Button
                            variant="primary"
                            size="sm"
                            onClick={() => {
                              setActiveSection('versions')
                              void handleValidatePreview()
                            }}
                          >
                            Go to Publish →
                          </Button>
                        ) : null}
                      </div>
                    </div>
                  ) : null}

                  <AdminEmployeeEditorSections
                    activeSection={effectiveEditorSection}
                    draft={draft}
                    setDraft={updateDraft}
                    catalog={catalog}
                    templates={templates}
                    selectedDept={selectedDept}
                    selectedPersistedEmployee={selectedPersistedEmployee}
                    selectedProviderMeta={selectedProviderMeta}
                    departmentJurisdictions={departmentJurisdictions}
                    preview={preview}
                    isValidating={isValidating}
                    isPublishing={isPublishing}
                    publishNote={publishNote}
                    setPublishNote={setPublishNote}
                    revisions={revisions}
                    rollingBackId={rollingBackId}
                    showTemplateCreator={showTemplateCreator}
                    setShowTemplateCreator={setShowTemplateCreator}
                    templateKeyInput={templateKeyInput}
                    setTemplateKeyInput={setTemplateKeyInput}
                    templateNameInput={templateNameInput}
                    setTemplateNameInput={setTemplateNameInput}
                    templateDescInput={templateDescInput}
                    setTemplateDescInput={setTemplateDescInput}
                    onApplyTemplate={handleApplyTemplate}
                    onSaveNewTemplateVersion={handleSaveNewTemplateVersion}
                    onSaveCurrentAsTemplate={handleSaveCurrentAsTemplate}
                    onPublish={handlePublish}
                    onRollbackRevision={handleRollbackRevision}
                    onCatalogChanged={reloadCatalogAndEmployees}
                    mailboxRefreshKey={mailboxRefreshKey}
                  />
                </>
              ) : null}
            </div>
          </div>
        ) : null}
      </div>

      <ConfirmDialog
        open={Boolean(pendingNavAction)}
        onClose={() => setPendingNavAction(null)}
        onConfirm={() => {
          const act = pendingNavAction
          setPendingNavAction(null)
          act?.()
        }}
        title="Discard Unsaved Draft Changes?"
        description="You have unsaved edits to this department AI employee draft. Discarding will lose unpersisted draft edits while keeping any published revision intact."
        confirmLabel="Discard Changes"
        cancelLabel="Stay & Keep Editing"
        confirmVariant="danger"
      />
    </WorkspaceShell>
  )
}
