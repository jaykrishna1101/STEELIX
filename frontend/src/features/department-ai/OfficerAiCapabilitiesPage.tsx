import { useCallback, useContext, useEffect, useMemo, useState } from 'react'
import {
  Button,
  ContextualSelector,
  InlineNotice,
  StatusBadge,
  Toolbar,
  type BadgeTone,
  type ContextualOption,
} from '../../components/ui'
import { WorkspaceShell } from '../../components/WorkspaceShell'
import { mapOfficerAiTab } from '../../routes/routeRegistry'
import { getCurrentCitizenSession, signOutAndRedirectToLogin } from '../../services/authService'
import { StaffScopeContext } from '../../services/staffScopeContext'
import { navigateSpa } from '../ai-support/tourEngine'
import { getOfficerNavItems } from '../officer-portal/officerNav'
import {
  createOfficerAiThread,
  fetchOfficerAiCapabilities,
  fetchOfficerAiThreadDetail,
  fetchOfficerAiThreads,
  resumeOfficerAiRun,
  sendOfficerAiMessage,
} from './api'
import { DepartmentEmailIntakePanel } from './components/DepartmentEmailIntakePanel'
import { OfficerKnowledgeCitationsPanel } from './components/OfficerKnowledgeCitationsPanel'
import { RunActivityPanel } from './components/RunActivityPanel'
import { SupervisorWorkAndDelegationSection } from './components/SupervisorOverviewPanels'
import { ToolActivityList } from './components/ToolActivityList'
import type {
  DepartmentAiThreadDetailResponse,
  DepartmentAiThreadSummary,
  DepartmentCapabilityView,
  OfficerAiCapabilitiesResponse,
} from './types'

type AiWorkspaceTab = 'assistant' | 'email_inbox' | 'work_delegation' | 'knowledge'

function formatHealthStatus(status: DepartmentCapabilityView['runtime_health']['status']): {
  label: string
  tone: BadgeTone
} {
  if (status === 'healthy') return { label: 'Verified Healthy', tone: 'success' }
  if (status === 'degraded') return { label: 'Degraded', tone: 'danger' }
  if (status === 'unverified') return { label: 'Unverified', tone: 'warning' }
  return { label: 'Unavailable', tone: 'neutral' }
}

export function OfficerAiCapabilitiesPage() {
  const staffScope = useContext(StaffScopeContext)
  const isSupervisor = Boolean(staffScope?.isSupervisor)
  const [userEmail, setUserEmail] = useState<string | null>(null)

  const [data, setData] = useState<OfficerAiCapabilitiesResponse | null>(null)
  const [selectedDeptId, setSelectedDeptId] = useState<string>('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [threads, setThreads] = useState<DepartmentAiThreadSummary[]>([])
  const [selectedThreadId, setSelectedThreadId] = useState<string>('')
  const [showRunActivity, setShowRunActivity] = useState(false)
  const [threadDetail, setThreadDetail] = useState<DepartmentAiThreadDetailResponse | null>(null)
  const hasAttentionRun = Boolean(
    threadDetail?.runs?.some(
      (r) => r.status === 'failed' || r.status === 'interrupted' || Boolean(r.resumable),
    ),
  )
  const activityPanelOpen = showRunActivity || hasAttentionRun
  const [threadsLoading, setThreadsLoading] = useState(false)
  const [refreshingDetail, setRefreshingDetail] = useState(false)
  const [sendingMessage, setSendingMessage] = useState(false)
  const [resumingRunId, setResumingRunId] = useState<string | null>(null)
  const [chatError, setChatError] = useState<string | null>(null)

  const [newThreadTitle, setNewThreadTitle] = useState('')
  const [grievanceRefInput, setGrievanceRefInput] = useState(() => {
    if (typeof window === 'undefined') return ''
    return new URLSearchParams(window.location.search).get('trackingRef')?.trim() ?? ''
  })
  const [activeTab, setActiveTab] = useState<AiWorkspaceTab>(() => {
    if (typeof window === 'undefined') return 'assistant'
    const params = new URLSearchParams(window.location.search)
    const tabParam = params.get('view') ?? params.get('tab')
    return mapOfficerAiTab(tabParam)
  })
  const [composerText, setComposerText] = useState('')
  const [showNewSessionForm, setShowNewSessionForm] = useState(false)

  useEffect(() => {
    let active = true
    void Promise.resolve(getCurrentCitizenSession()).then((s) => {
      if (active) setUserEmail(s?.email ?? null)
    })
    return () => {
      active = false
    }
  }, [])

  const loadThreadsForDepartment = useCallback(async (departmentId: string, preferredThreadId?: string) => {
    setThreadsLoading(true)
    setChatError(null)
    try {
      const list = await fetchOfficerAiThreads(departmentId)
      const safeList = Array.isArray(list) ? list : []
      setThreads(safeList)
      const nextId =
        (preferredThreadId && safeList.some((t) => t.id === preferredThreadId)
          ? preferredThreadId
          : safeList[0]?.id) ?? ''
      setSelectedThreadId(nextId)
      if (nextId) {
        const detail = await fetchOfficerAiThreadDetail(nextId)
        setThreadDetail(detail)
      } else {
        setThreadDetail(null)
      }
    } catch {
      setThreads([])
      setSelectedThreadId('')
      setThreadDetail(null)
    } finally {
      setThreadsLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    const loadInitial = async () => {
      try {
        const response = await fetchOfficerAiCapabilities()
        if (!active) return
        setData(response)
        if (response.staff_departments.length > 0) {
          const initialDept = response.staff_departments[0]
          setSelectedDeptId(initialDept.department_id)
          if (initialDept.published) {
            void loadThreadsForDepartment(initialDept.department_id)
          }
        }
      } catch (err) {
        if (!active) return
        setError(
          err instanceof Error
            ? err.message
            : 'Unable to load published department AI capabilities.',
        )
      } finally {
        if (active) setLoading(false)
      }
    }
    void loadInitial()
    return () => {
      active = false
    }
  }, [loadThreadsForDepartment])

  const handleDepartmentChange = async (departmentId: string) => {
    setSelectedDeptId(departmentId)
    setLoading(true)
    setError(null)
    setChatError(null)
    try {
      const response = await fetchOfficerAiCapabilities(departmentId || undefined)
      setData(response)
      const dept =
        response.staff_departments.find((d) => d.department_id === departmentId) ??
        response.staff_departments[0]
      if (dept?.published) {
        await loadThreadsForDepartment(dept.department_id)
      } else {
        setThreads([])
        setSelectedThreadId('')
        setThreadDetail(null)
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to load published department AI capabilities.',
      )
    } finally {
      setLoading(false)
    }
  }

  const activeDepartmentView =
    data?.staff_departments.find((d) => d.department_id === selectedDeptId) ??
    data?.staff_departments[0] ??
    null

  const handleSelectThread = async (threadId: string) => {
    setSelectedThreadId(threadId)
    setChatError(null)
    if (!threadId) {
      setThreadDetail(null)
      return
    }
    setRefreshingDetail(true)
    try {
      const detail = await fetchOfficerAiThreadDetail(threadId)
      setThreadDetail(detail)
    } catch (err) {
      setChatError(err instanceof Error ? err.message : 'Unable to load thread details.')
    } finally {
      setRefreshingDetail(false)
    }
  }

  const handleRefreshDetail = useCallback(async () => {
    if (!selectedThreadId) return
    setRefreshingDetail(true)
    try {
      const detail = await fetchOfficerAiThreadDetail(selectedThreadId)
      setThreadDetail(detail)
    } catch (err) {
      setChatError(err instanceof Error ? err.message : 'Unable to refresh run state.')
    } finally {
      setRefreshingDetail(false)
    }
  }, [selectedThreadId])

  const hasInFlightRun = Boolean(
    threadDetail?.runs.some((r) => r.status === 'running' || r.status === 'queued'),
  )

  useEffect(() => {
    if (!hasInFlightRun || !selectedThreadId) return
    const timer = window.setInterval(() => {
      void handleRefreshDetail()
    }, 2000)
    return () => {
      window.clearInterval(timer)
    }
  }, [hasInFlightRun, selectedThreadId, handleRefreshDetail])

  const handleCreateThread = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!activeDepartmentView) return
    setChatError(null)
    setThreadsLoading(true)
    try {
      const created = await createOfficerAiThread({
        department_id: activeDepartmentView.department_id,
        title: newThreadTitle.trim() || `${activeDepartmentView.department_name} Inquiry`,
        grievance_ref_or_id: grievanceRefInput.trim() || null,
      })
      setNewThreadTitle('')
      setShowNewSessionForm(false)
      await loadThreadsForDepartment(activeDepartmentView.department_id, created.id)
    } catch (err) {
      setChatError(err instanceof Error ? err.message : 'Unable to create conversation thread.')
      setThreadsLoading(false)
    }
  }

  const handleSendMessage = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!activeDepartmentView || !composerText.trim() || sendingMessage) return
    setChatError(null)
    setSendingMessage(true)
    try {
      let targetThreadId = selectedThreadId
      if (!targetThreadId) {
        const created = await createOfficerAiThread({
          department_id: activeDepartmentView.department_id,
          title:
            grievanceRefInput.trim()
              ? `Case ${grievanceRefInput.trim()}`
              : `${activeDepartmentView.department_name} Session`,
          grievance_ref_or_id: grievanceRefInput.trim() || null,
        })
        targetThreadId = created.id
        setSelectedThreadId(created.id)
      }

      const idempotencyKey =
        typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
          ? crypto.randomUUID()
          : `turn-${Date.now()}`

      await sendOfficerAiMessage(targetThreadId, {
        content: composerText.trim(),
        grievance_ref_or_id: grievanceRefInput.trim() || null,
        idempotency_key: idempotencyKey,
      })
      setComposerText('')
      const refreshedList = await fetchOfficerAiThreads(activeDepartmentView.department_id)
      setThreads(Array.isArray(refreshedList) ? refreshedList : [])
      const updatedDetail = await fetchOfficerAiThreadDetail(targetThreadId)
      setThreadDetail(updatedDetail)
    } catch (err) {
      setChatError(
        err instanceof Error
          ? err.message
          : 'The department AI employee run failed to complete.',
      )
      if (selectedThreadId) {
        try {
          const updatedDetail = await fetchOfficerAiThreadDetail(selectedThreadId)
          setThreadDetail(updatedDetail)
        } catch {
          // Keep existing error banner
        }
      }
    } finally {
      setSendingMessage(false)
    }
  }

  const handleResumeRun = async (runId: string) => {
    if (!activeDepartmentView || resumingRunId) return
    setChatError(null)
    setResumingRunId(runId)
    try {
      await resumeOfficerAiRun(runId)
      const refreshedList = await fetchOfficerAiThreads(activeDepartmentView.department_id)
      setThreads(Array.isArray(refreshedList) ? refreshedList : [])
      if (selectedThreadId) {
        const updatedDetail = await fetchOfficerAiThreadDetail(selectedThreadId)
        setThreadDetail(updatedDetail)
      }
    } catch (err) {
      setChatError(
        err instanceof Error ? err.message : 'Unable to resume the interrupted AI run.',
      )
      if (selectedThreadId) {
        try {
          const updatedDetail = await fetchOfficerAiThreadDetail(selectedThreadId)
          setThreadDetail(updatedDetail)
        } catch {
          // Keep existing error alert
        }
      }
    } finally {
      setResumingRunId(null)
    }
  }

  const openGrievance = (ref: string) => {
    navigateSpa(`/officer/grievances/${encodeURIComponent(ref)}`)
  }

  const selectorOptions = useMemo<ContextualOption[]>(() => {
    const opts: ContextualOption[] = [
      { value: 'assistant', label: 'Assistant' },
      { value: 'work_delegation', label: 'AI Work & Delegations' },
      { value: 'knowledge', label: 'Knowledge Base' },
      { value: 'email_inbox', label: 'Department Mail' },
    ]
    return opts
  }, [])

  // Hide unimplemented mock tools so only verified backend capabilities are displayed
  const implementedToolGrants = useMemo(() => {
    return (activeDepartmentView?.tool_grants ?? []).filter(
      (g) => g.tool_name !== 'recommend_triage',
    )
  }, [activeDepartmentView])

  return (
    <WorkspaceShell
      workspaceLabel={isSupervisor ? 'OFFICER & SUPERVISOR WORKSPACE' : 'OFFICER WORKSPACE'}
      breadcrumb="LOKSUNO / OFFICER / AI COMPANION"
      title="AI Companion"
      subtitle="Consult your department AI assistant with grievance context, review work items, and search SOP knowledge."
      navItems={getOfficerNavItems('/officer/ai', { isSupervisor })}
      userLabel={userEmail}
      onSignOut={() => void signOutAndRedirectToLogin()}
    >
      <div className="space-y-4">
        <Toolbar
          leading={
            <ContextualSelector
              label="AI Companion view"
              value={activeTab}
              options={selectorOptions}
              onChange={(next) => setActiveTab(next as AiWorkspaceTab)}
            />
          }
          actions={
            <div className="flex flex-wrap items-center gap-2">
              {data && data.staff_departments.length > 1 && (
                <select
                  id="officer-dept-select"
                  aria-label="Authorized Department"
                  value={activeDepartmentView?.department_id ?? ''}
                  onChange={(e) => {
                    void handleDepartmentChange(e.target.value)
                  }}
                  className="rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs"
                >
                  {data.staff_departments.map((d) => (
                    <option key={d.department_id} value={d.department_id}>
                      {d.department_name} ({d.source_department_id})
                    </option>
                  ))}
                </select>
              )}
              <Button
                size="sm"
                variant="secondary"
                onClick={() => navigateSpa('/officer?view=mail')}
              >
                Open Mail in Inbox
              </Button>
            </div>
          }
        />

        {loading && (
          <div className="rounded-lg border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-5 text-xs text-[var(--ls-muted)]">
            Loading department AI workspace…
          </div>
        )}

        {error && (
          <InlineNotice tone="danger" title="Unable to load AI Companion" description={error} />
        )}

        {/* Department Mail stays accessible even when AI employee is unpublished (F-51) */}
        {!loading && activeTab === 'email_inbox' && (
          <DepartmentEmailIntakePanel
            departmentId={activeDepartmentView?.department_id}
            onOpenGrievance={openGrievance}
          />
        )}

        {!loading && !error && activeTab !== 'email_inbox' && activeDepartmentView && (
          !activeDepartmentView.published ? (
            <div className="rounded-lg border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-6 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-base font-semibold text-[var(--ls-ink)]">
                  {activeDepartmentView.department_name}
                </h2>
                <StatusBadge label="AI Employee Not Published" tone="neutral" />
              </div>
              <p className="text-xs text-[var(--ls-muted)]">
                {activeDepartmentView.runtime_health.detail} Department Mail in your Inbox remains fully operational even while the AI employee draft is unpublished.
              </p>
            </div>
          ) : (
            <div className="space-y-4">
              {/* Compact header strip replacing card wall */}
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--ls-divider)] bg-[var(--ls-surface)] px-4 py-3 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold text-sm text-[var(--ls-ink)]">
                    {activeDepartmentView.employee_name}
                  </span>
                  <StatusBadge
                    label={`v${activeDepartmentView.published_revision_number}`}
                    tone="success"
                  />
                  <span className="font-mono text-[11px] text-[var(--ls-muted)]">
                    {activeDepartmentView.source_department_id}
                  </span>
                  <span className="text-[var(--ls-muted)] hidden sm:inline">
                    · {activeDepartmentView.model_name}
                  </span>
                </div>
                <StatusBadge
                  label={formatHealthStatus(activeDepartmentView.runtime_health.status).label}
                  tone={formatHealthStatus(activeDepartmentView.runtime_health.status).tone}
                />
              </div>

              {activeTab === 'work_delegation' && (
                <SupervisorWorkAndDelegationSection onOpenGrievance={openGrievance} />
              )}

              {activeTab === 'knowledge' && (
                <OfficerKnowledgeCitationsPanel departmentId={activeDepartmentView.department_id} />
              )}

              {activeTab === 'assistant' && (
                <>
                  <div className="space-y-4">
                    <section
                      className="rounded-lg border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4"
                      aria-label="Officer AI Employee Conversation"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ls-divider)] pb-3">
                        <div>
                          <h2 className="text-sm font-semibold text-[var(--ls-ink)]">
                            Consult {activeDepartmentView.employee_name}
                          </h2>
                          <p className="text-xs text-[var(--ls-muted)]">
                            Scoped to authorized grievances, SLA deadlines, and approved SOPs.
                          </p>
                        </div>
                        <div className="flex flex-wrap items-center gap-2">
                          {threads.length > 0 && (
                            <select
                              aria-label="Conversation Thread"
                              value={selectedThreadId}
                              onChange={(e) => {
                                void handleSelectThread(e.target.value)
                              }}
                              className="max-w-[220px] rounded border border-[var(--ls-border)] bg-white px-2.5 py-1 text-xs text-[var(--ls-ink)]"
                            >
                              {threads.map((t) => (
                                <option key={t.id} value={t.id}>
                                  {t.title}
                                  {t.grievance_ref ? ` (${t.grievance_ref})` : ''}
                                </option>
                              ))}
                            </select>
                          )}
                          <Button
                            size="sm"
                            variant="secondary"
                            aria-expanded={activityPanelOpen}
                            onClick={() => setShowRunActivity((prev) => !prev)}
                          >
                            {activityPanelOpen
                              ? 'Hide Activity'
                              : `Activity & Traces (${threadDetail?.runs.length ?? 0})`}
                          </Button>
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => setShowNewSessionForm((prev) => !prev)}
                          >
                            {showNewSessionForm ? 'Cancel' : 'New Session'}
                          </Button>
                        </div>
                      </div>

                      {showNewSessionForm && (
                        <form
                          onSubmit={(e) => {
                            void handleCreateThread(e)
                          }}
                          className="mt-3 grid grid-cols-1 gap-2 rounded border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-3 text-xs sm:grid-cols-3"
                        >
                          <input
                            type="text"
                            placeholder="Session title"
                            value={newThreadTitle}
                            onChange={(e) => setNewThreadTitle(e.target.value)}
                            className="rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs"
                          />
                          <input
                            type="text"
                            placeholder="Grievance ref (optional)"
                            value={grievanceRefInput}
                            onChange={(e) => setGrievanceRefInput(e.target.value)}
                            className="rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs"
                          />
                          <Button type="submit" size="sm" loading={threadsLoading}>
                            Create Session
                          </Button>
                        </form>
                      )}

                      {chatError && (
                        <div className="mt-3">
                          <InlineNotice tone="danger" title="Run error" description={chatError} />
                        </div>
                      )}

                      <div className="mt-3 max-h-[380px] space-y-3 overflow-y-auto pr-1">
                        {threadsLoading && !threadDetail ? (
                          <div className="rounded border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-4 text-xs text-[var(--ls-muted)]">
                            Loading saved conversation history…
                          </div>
                        ) : threadDetail && threadDetail.messages.length > 0 ? (
                          threadDetail.messages.map((msg) => (
                            <div
                              key={msg.id}
                              className={`rounded-md border p-3 text-xs ${
                                msg.role === 'officer'
                                  ? 'border-[var(--ls-brand-200)] bg-white'
                                  : 'border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)]'
                              }`}
                            >
                              <div className="mb-1 flex items-center justify-between gap-2 text-[11px] text-[var(--ls-muted)]">
                                <span className="font-semibold text-[var(--ls-ink)]">
                                  {msg.role === 'officer'
                                    ? 'Officer'
                                    : activeDepartmentView.employee_name ?? 'AI Employee'}
                                </span>
                                <span>{new Date(msg.created_at).toLocaleTimeString()}</span>
                              </div>
                              <div className="whitespace-pre-wrap text-[var(--ls-ink)]">
                                {msg.content}
                              </div>
                              {(msg.tool_calls_summary?.length ?? 0) > 0 && (
                                <div className="mt-2.5">
                                  <ToolActivityList items={msg.tool_calls_summary} />
                                </div>
                              )}
                            </div>
                          ))
                        ) : (
                          <div className="rounded border border-dashed border-[var(--ls-divider)] bg-white p-4 text-xs text-[var(--ls-muted)]">
                            Ask a question below to inspect an authorized grievance or department SLA policy.
                          </div>
                        )}
                      </div>

                      <form
                        onSubmit={(e) => {
                          void handleSendMessage(e)
                        }}
                        className="mt-3 space-y-2 border-t border-[var(--ls-divider)] pt-3"
                      >
                        <div className="flex flex-wrap items-center gap-2">
                          <label
                            htmlFor="officer-grievance-ref"
                            className="text-[11px] font-medium text-[var(--ls-muted)]"
                          >
                            Grievance Ref (optional):
                          </label>
                          <input
                            id="officer-grievance-ref"
                            type="text"
                            placeholder="e.g. LS-2026-00012 or UUID"
                            value={grievanceRefInput}
                            onChange={(e) => setGrievanceRefInput(e.target.value)}
                            className="w-56 rounded border border-[var(--ls-border)] bg-white px-2.5 py-1 text-xs"
                          />
                        </div>
                        <textarea
                          aria-label="Ask department AI employee"
                          rows={3}
                          value={composerText}
                          onChange={(e) => setComposerText(e.target.value)}
                          placeholder="What is the current status of grievance LS-2026-00012?"
                          className="w-full rounded border border-[var(--ls-border)] bg-white p-2.5 text-xs text-[var(--ls-ink)]"
                        />
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[11px] text-[var(--ls-muted)]">
                            Human approval required for status, assignment, or email replies.
                          </span>
                          <Button
                            type="submit"
                            size="sm"
                            loading={sendingMessage}
                            disabled={!composerText.trim()}
                          >
                            Ask AI Employee
                          </Button>
                        </div>
                      </form>
                    </section>

                    {activityPanelOpen && (
                      <RunActivityPanel
                        runs={threadDetail?.runs ?? []}
                        executionEvents={threadDetail?.execution_events ?? []}
                        refreshing={refreshingDetail}
                        resumingRunId={resumingRunId}
                        onRefresh={() => {
                          void handleRefreshDetail()
                        }}
                        onResumeRun={(runId) => {
                          void handleResumeRun(runId)
                        }}
                      />
                    )}
                  </div>

                  {/* Advanced capabilities tucked cleanly into progressive disclosure */}
                  <details className="rounded-lg border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4">
                    <summary className="cursor-pointer text-xs font-semibold text-[var(--ls-ink)]">
                      Published Scope, Tools ({implementedToolGrants.length}) &amp; Connections ({activeDepartmentView.configured_connections.length})
                    </summary>
                    <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2 text-xs">
                      <div className="space-y-2">
                        <h3 className="font-semibold text-[var(--ls-ink)]">Authorized Tools</h3>
                        {implementedToolGrants.length > 0 ? (
                          <ul className="space-y-1.5">
                            {implementedToolGrants.map((g) => (
                              <li
                                key={g.tool_name}
                                className="flex items-center justify-between gap-2 rounded border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] px-2.5 py-1.5"
                              >
                                <span className="font-medium text-[var(--ls-ink)]">{g.display_name}</span>
                                <StatusBadge
                                  label={g.requires_human_approval ? 'Approval gated' : 'Read / Propose'}
                                  tone={g.requires_human_approval ? 'warning' : 'success'}
                                />
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <p className="text-[var(--ls-muted)]">No active tools configured.</p>
                        )}
                      </div>

                      <div className="space-y-2">
                        <h3 className="font-semibold text-[var(--ls-ink)]">Connections &amp; Limits</h3>
                        {activeDepartmentView.configured_connections.length > 0 ? (
                          <ul className="space-y-1.5">
                            {activeDepartmentView.configured_connections.map((conn) => (
                              <li
                                key={conn.connector_key}
                                className="flex items-center justify-between gap-2 rounded border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] px-2.5 py-1.5"
                              >
                                <span>{conn.display_name}</span>
                                <StatusBadge
                                  label={
                                    conn.verification_status === 'verified'
                                      ? 'Verified'
                                      : 'Unverified'
                                  }
                                  tone={conn.verification_status === 'verified' ? 'success' : 'warning'}
                                />
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <p className="text-[var(--ls-muted)]">No external connectors enabled.</p>
                        )}
                      </div>
                    </div>
                  </details>
                </>
              )}
            </div>
          )
        )}
      </div>
    </WorkspaceShell>
  )
}
