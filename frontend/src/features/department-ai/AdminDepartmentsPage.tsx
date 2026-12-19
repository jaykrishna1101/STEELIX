import React, { useCallback, useEffect, useMemo, useState } from 'react'
import { WorkspaceShell } from '../../components/WorkspaceShell'
import {
  Button,
  DataTable,
  InlineNotice,
  ModalDialog,
  SearchInput,
  Select,
  StatusBadge,
  Toolbar,
  type BadgeTone,
  type DataTableColumn,
} from '../../components/ui'
import { AdminAuthStateView } from '../admin/AdminAuthGate'
import { useAdminSessionGate } from '../admin/useAdminSessionGate'
import { getAdminNavItems } from '../admin/adminNav'
import { navigateSpa } from '../ai-support/tourEngine'
import { fetchAdminAiCatalog, fetchAiTemplates, fetchDepartmentAiEmployees } from './api'
import { DepartmentProvisioningAndSplitPanel } from './components/DepartmentProvisioningAndSplitPanel'
import type {
  AdminAiCatalogResponse,
  AgentTemplateSummary,
  DepartmentAgentRecord,
  DepartmentReferenceOption,
} from './types'

type ConfigFilter = 'all' | 'published' | 'draft' | 'paused' | 'unconfigured'

interface DepartmentRow {
  dept: DepartmentReferenceOption
  employee: DepartmentAgentRecord | null
  configState: 'Published' | 'Draft changes' | 'Paused' | 'Setup required'
  tone: BadgeTone
}

export const AdminDepartmentsPage: React.FC = () => {
  const auth = useAdminSessionGate()
  const [catalog, setCatalog] = useState<AdminAiCatalogResponse | null>(null)
  const [employees, setEmployees] = useState<DepartmentAgentRecord[]>([])
  const [templates, setTemplates] = useState<AgentTemplateSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [search, setSearch] = useState('')
  const [configFilter, setConfigFilter] = useState<ConfigFilter>('all')
  const [createOpen, setCreateOpen] = useState(false)

  const loadData = useCallback(async () => {
    if (auth.status !== 'authorized') return
    setLoading(true)
    setError(null)
    try {
      const [cat, tmpl, emps] = await Promise.all([
        fetchAdminAiCatalog(),
        fetchAiTemplates(),
        fetchDepartmentAiEmployees(),
      ])
      setCatalog(cat)
      setTemplates(tmpl)
      setEmployees(emps)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load departments catalog.')
    } finally {
      setLoading(false)
    }
  }, [auth.status])

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadData()
    }, 0)
    return () => {
      window.clearTimeout(timer)
    }
  }, [loadData])

  const rows = useMemo<DepartmentRow[]>(() => {
    if (!catalog) return []
    const empByDept = new Map(employees.map((e) => [e.department_id, e]))
    const cleanQuery = search.trim().toLowerCase()

    return catalog.departments
      .map((dept): DepartmentRow => {
        const employee = empByDept.get(dept.id) ?? null
        let configState: DepartmentRow['configState'] = 'Setup required'
        let tone: BadgeTone = 'neutral'
        if (employee) {
          if (employee.status === 'paused') {
            configState = 'Paused'
            tone = 'warning'
          } else if (employee.active_published_revision) {
            configState = 'Published'
            tone = 'success'
          } else {
            configState = 'Draft changes'
            tone = 'info'
          }
        }
        return { dept, employee, configState, tone }
      })
      .filter((row) => {
        if (configFilter === 'published' && row.configState !== 'Published') return false
        if (configFilter === 'draft' && row.configState !== 'Draft changes') return false
        if (configFilter === 'paused' && row.configState !== 'Paused') return false
        if (configFilter === 'unconfigured' && row.configState !== 'Setup required') return false
        if (cleanQuery) {
          const hay = `${row.dept.department_name} ${row.dept.source_department_id} ${row.employee?.employee_name ?? ''}`.toLowerCase()
          return hay.includes(cleanQuery)
        }
        return true
      })
  }, [catalog, configFilter, employees, search])

  if (auth.status !== 'authorized') {
    return <AdminAuthStateView auth={auth} />
  }

  const columns: DataTableColumn<DepartmentRow>[] = [
    {
      id: 'department',
      header: 'Department',
      renderCell: (row) => (
        <div>
          <div className="font-medium text-[var(--ls-ink)]">{row.dept.department_name}</div>
          {row.dept.service_scope ? (
            <div className="text-[11px] text-[var(--ls-muted)] line-clamp-1">
              {row.dept.service_scope}
            </div>
          ) : null}
        </div>
      ),
    },
    {
      id: 'code',
      header: 'Code',
      renderCell: (row) => (
        <code className="font-mono text-xs text-[var(--ls-ink-secondary)]">
          {row.dept.source_department_id}
        </code>
      ),
    },
    {
      id: 'employee',
      header: 'AI employee',
      renderCell: (row) =>
        row.employee ? (
          <span className="text-[var(--ls-ink)]">
            {row.employee.employee_name}
            {row.employee.active_published_revision
              ? ` (v${row.employee.active_published_revision.revision_number})`
              : ''}
          </span>
        ) : (
          <span className="text-[var(--ls-muted)]">Not configured</span>
        ),
    },
    {
      id: 'configuration',
      header: 'Configuration',
      renderCell: (row) => <StatusBadge label={row.configState} tone={row.tone} />,
    },
    {
      id: 'scope',
      header: 'Scope',
      renderCell: (row) => (
        <span className="ls-tabular text-[var(--ls-muted)]">
          {row.dept.jurisdiction_ids.length} jurisdiction(s)
        </span>
      ),
    },
  ]

  return (
    <WorkspaceShell
      workspaceLabel="LokSuno Administration"
      navAriaLabel="Administration navigation"
      navItems={getAdminNavItems('/admin/departments')}
      title="Departments"
      subtitle="Data-driven civic departments, bound jurisdictions, AI employees, and organizational structure."
      headerAction={
        <Button variant="primary" size="sm" onClick={() => setCreateOpen(true)}>
          + New department
        </Button>
      }
      userLabel={auth.email}
      onSignOut={() => void auth.signOutToLogin()}
      showEmergencyCall={false}
    >
      <div className="space-y-4">
        {error && <InlineNotice tone="danger" description={error} />}

        <div className="overflow-hidden rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)]">
          <Toolbar
            leading={
              <SearchInput
                ariaLabel="Find a department"
                placeholder="Find a department by name, code, or AI employee…"
                value={search}
                onChange={setSearch}
                loading={loading}
                className="min-w-[220px] max-w-sm"
              />
            }
            actions={
              <Select
                aria-label="Filter by configuration status"
                value={configFilter}
                onChange={(e) => setConfigFilter(e.target.value as ConfigFilter)}
                className="w-auto min-w-[160px]"
              >
                <option value="all">All configurations</option>
                <option value="published">Published</option>
                <option value="draft">Draft changes</option>
                <option value="paused">Paused</option>
                <option value="unconfigured">Setup required</option>
              </Select>
            }
          />

          <DataTable<DepartmentRow>
            ariaLabel="Departments directory"
            columns={columns}
            rows={rows}
            getRowKey={(r) => r.dept.id}
            onRowActivate={(r) =>
              navigateSpa(
                `/admin/departments/${encodeURIComponent(r.dept.source_department_id)}?section=overview`,
              )
            }
            loading={loading}
            loadingState={
              <p className="p-6 text-center text-xs text-[var(--ls-muted)]">
                Loading departments…
              </p>
            }
            emptyState={
              <p className="p-6 text-center text-xs text-[var(--ls-muted)]">
                No departments matched the current filter.
              </p>
            }
          />
        </div>
      </div>

      <ModalDialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="New Department"
        description="Provision a department dynamically using authoritative jurisdictions and category policies."
        size="lg"
      >
        {catalog ? (
          <DepartmentProvisioningAndSplitPanel
            departments={catalog.departments}
            jurisdictions={catalog.jurisdictions}
            categories={catalog.category_policies}
            templates={templates}
            mode="create"
            onCatalogChanged={async () => {
              await loadData()
              setCreateOpen(false)
            }}
          />
        ) : (
          <p className="text-xs text-[var(--ls-muted)]">Loading catalog options…</p>
        )}
      </ModalDialog>
    </WorkspaceShell>
  )
}
