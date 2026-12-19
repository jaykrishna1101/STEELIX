import React, { useEffect, useMemo, useState } from 'react'
import { Button, ConfirmDialog, FormField, InlineNotice, Input, Select, StatusBadge } from '../../../components/ui'
import {
  applyDepartmentSplit,
  createAdminDepartment,
  fetchDepartmentSplitPlans,
  previewDepartmentSplit,
} from '../api'
import type {
  AgentTemplateSummary,
  CategoryPolicySummary,
  DepartmentReferenceOption,
  DepartmentSplitPlanView,
  JurisdictionReferenceOption,
  WorkItemMigrationDecision,
} from '../types'

interface DepartmentProvisioningAndSplitPanelProps {
  departments: DepartmentReferenceOption[]
  jurisdictions: JurisdictionReferenceOption[]
  categories: CategoryPolicySummary[]
  templates: AgentTemplateSummary[]
  onCatalogChanged: () => Promise<void>
  mode?: 'both' | 'create' | 'split'
  lockedSourceDepartmentId?: string | null
}

export const DepartmentProvisioningAndSplitPanel: React.FC<
  DepartmentProvisioningAndSplitPanelProps
> = ({
  departments,
  jurisdictions,
  categories,
  templates,
  onCatalogChanged,
  mode = 'both',
  lockedSourceDepartmentId = null,
}) => {
  // Add Department form state (zero hardcoded department examples as defaults)
  const [sourceDeptId, setSourceDeptId] = useState('')
  const [deptName, setDeptName] = useState('')
  const [serviceScope, setServiceScope] = useState('')
  const [selectedJurisdictionIds, setSelectedJurisdictionIds] = useState<string[]>([])
  const [catCode, setCatCode] = useState('')
  const [catName, setCatName] = useState('')
  const [catSubcategory, setCatSubcategory] = useState('')
  const [catSlaDays, setCatSlaDays] = useState(5)
  const [provisionTemplateId, setProvisionTemplateId] = useState<string>('')
  const [employeeName, setEmployeeName] = useState('')
  const [autoPublishEmployee, setAutoPublishEmployee] = useState(true)
  const [isCreatingDept, setIsCreatingDept] = useState(false)

  // Split Department wizard state — explicit admin-defined successors, jurisdictions & category routing
  const [splitPlans, setSplitPlans] = useState<DepartmentSplitPlanView[]>([])
  const [splitSourceDeptId, setSplitSourceDeptId] = useState<string>(
    lockedSourceDepartmentId || departments[0]?.id || '',
  )
  const effectiveSourceDeptId = lockedSourceDepartmentId || splitSourceDeptId || departments[0]?.id || ''
  const sourceDept = useMemo(
    () => departments.find((d) => d.id === effectiveSourceDeptId) ?? null,
    [departments, effectiveSourceDeptId],
  )
  const sourceCategories = useMemo(
    () => categories.filter((c) => c.responsible_department_id === effectiveSourceDeptId),
    [categories, effectiveSourceDeptId],
  )

  const [successorACode, setSuccessorACode] = useState('')
  const [successorAName, setSuccessorAName] = useState('')
  const [successorAScope, setSuccessorAScope] = useState('')
  const [successorAJurisdictions, setSuccessorAJurisdictions] = useState<string[]>(
    () => sourceDept?.jurisdiction_ids ?? [],
  )
  const [successorBCode, setSuccessorBCode] = useState('')
  const [successorBName, setSuccessorBName] = useState('')
  const [successorBScope, setSuccessorBScope] = useState('')
  const [successorBJurisdictions, setSuccessorBJurisdictions] = useState<string[]>(
    () => sourceDept?.jurisdiction_ids ?? [],
  )
  const [categoryMappings, setCategoryMappings] = useState<Record<string, 'A' | 'B' | ''>>({})
  const [effectiveAt, setEffectiveAt] = useState(() => new Date().toISOString().slice(0, 16))
  const [activePlan, setActivePlan] = useState<DepartmentSplitPlanView | null>(null)
  const [decisionsByWorkItem, setDecisionsByWorkItem] = useState<Record<string, WorkItemMigrationDecision>>({})
  const [retireSourceDept, setRetireSourceDept] = useState(true)
  const [isPreviewing, setIsPreviewing] = useState(false)
  const [isApplying, setIsApplying] = useState(false)
  const [confirmApplyOpen, setConfirmApplyOpen] = useState(false)

  const [error, setError] = useState<string | null>(null)
  const [banner, setBanner] = useState<string | null>(null)

  const [prevSyncedSourceDeptId, setPrevSyncedSourceDeptId] = useState<string>(
    sourceDept?.id ?? '',
  )
  if (sourceDept && prevSyncedSourceDeptId !== sourceDept.id) {
    setPrevSyncedSourceDeptId(sourceDept.id)
    setSplitSourceDeptId(sourceDept.id)
    setSuccessorAJurisdictions(sourceDept.jurisdiction_ids)
    setSuccessorBJurisdictions(sourceDept.jurisdiction_ids)
    setCategoryMappings({})
    setActivePlan(null)
  }

  useEffect(() => {
    let active = true
    if (mode === 'create' || typeof fetchDepartmentSplitPlans !== 'function') {
      return () => {
        active = false
      }
    }
    Promise.resolve(fetchDepartmentSplitPlans())
      .then((plans) => {
        if (!active || !Array.isArray(plans)) return
        setSplitPlans(
          lockedSourceDepartmentId
            ? plans.filter((p) => p.source_department_id === lockedSourceDepartmentId)
            : plans,
        )
      })
      .catch(() => {
        // Non-blocking: split plans remain empty if unavailable
      })
    return () => {
      active = false
    }
  }, [lockedSourceDepartmentId, mode])

  const invalidateSplitPreview = () => {
    if (activePlan) {
      setActivePlan(null)
    }
  }

  const toggleJurisdiction = (id: string) => {
    setSelectedJurisdictionIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    )
  }

  const toggleSuccessorJurisdiction = (side: 'A' | 'B', id: string) => {
    invalidateSplitPreview()
    const setter = side === 'A' ? setSuccessorAJurisdictions : setSuccessorBJurisdictions
    setter((prev) => (prev.includes(id) ? prev.filter((j) => j !== id) : [...prev, id]))
  }

  const handleCreateDepartment = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setBanner(null)
    if (!sourceDeptId.trim() || !deptName.trim() || !serviceScope.trim()) {
      setError('Department code, name, and service scope are required.')
      return
    }
    setIsCreatingDept(true)
    try {
      const created = await createAdminDepartment({
        source_department_id: sourceDeptId.trim().toUpperCase(),
        department_name: deptName.trim(),
        service_scope: serviceScope.trim(),
        jurisdiction_type: 'WARD',
        is_exempt_24x7: false,
        existing_jurisdiction_ids: selectedJurisdictionIds,
        new_jurisdictions: [],
        categories:
          catCode.trim() && catName.trim()
            ? [
                {
                  category_id: catCode.trim().toUpperCase(),
                  category_name: catName.trim(),
                  subcategory: catSubcategory.trim() || catName.trim(),
                  default_assignee_label: 'Department Inspector',
                  sla_days: catSlaDays,
                  sensitive: false,
                  identity_hiding: false,
                  default_priority: 'MEDIUM',
                  auto_resolution_allowed: false,
                  policy_note: 'Provisioned via Platform Admin Department Catalogue',
                },
              ]
            : [],
        provision_template_id: provisionTemplateId || null,
        employee_name: employeeName.trim() || null,
        auto_publish_employee: autoPublishEmployee,
      })
      setBanner(
        `Created department ${created.department.department_name} (${created.department.source_department_id}) with ${created.categories.length} category policy and ${created.provisioned_employee ? `employee "${created.provisioned_employee.employee_name}"` : 'no initial employee'}.`,
      )
      setSourceDeptId('')
      setDeptName('')
      setServiceScope('')
      setCatCode('')
      setCatName('')
      setCatSubcategory('')
      await onCatalogChanged()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create department.')
    } finally {
      setIsCreatingDept(false)
    }
  }

  const handlePreviewSplit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setBanner(null)
    if (!effectiveSourceDeptId) {
      setError('Select a source department to split.')
      return
    }
    const codeA = successorACode.trim().toUpperCase()
    const codeB = successorBCode.trim().toUpperCase()
    if (!codeA || !successorAName.trim() || !codeB || !successorBName.trim()) {
      setError('Enter explicit department codes and names for both Successor A and Successor B.')
      return
    }
    if (codeA === codeB) {
      setError('Successor A and Successor B must have distinct department codes.')
      return
    }

    const unmapped = sourceCategories.filter((c) => !categoryMappings[c.category_id])
    if (unmapped.length > 0) {
      setError(
        `Assign every source category explicitly before previewing (${unmapped.map((u) => u.category_name).join(', ')}).`,
      )
      return
    }

    const routingRules = sourceCategories.map((cat) => ({
      category_id: cat.category_id,
      target_source_department_id: categoryMappings[cat.category_id] === 'B' ? codeB : codeA,
    }))

    setIsPreviewing(true)
    try {
      const plan = await previewDepartmentSplit({
        source_department_id: effectiveSourceDeptId,
        effective_at: new Date(effectiveAt).toISOString(),
        successors: [
          {
            source_department_id: codeA,
            department_name: successorAName.trim(),
            service_scope: successorAScope.trim() || successorAName.trim(),
            jurisdiction_ids: successorAJurisdictions,
            template_id: provisionTemplateId || null,
            employee_name: `${successorAName.trim()} AI Coordinator`,
          },
          {
            source_department_id: codeB,
            department_name: successorBName.trim(),
            service_scope: successorBScope.trim() || successorBName.trim(),
            jurisdiction_ids: successorBJurisdictions,
            template_id: provisionTemplateId || null,
            employee_name: `${successorBName.trim()} AI Coordinator`,
          },
        ],
        routing_rules: routingRules,
        work_decisions: [],
      })
      setActivePlan(plan)

      const initialDecisions: Record<string, WorkItemMigrationDecision> = {}
      for (const item of plan.open_work_inventory.items ?? []) {
        initialDecisions[item.work_item_id] = {
          work_item_id: item.work_item_id,
          action: item.is_running ? 'keep_pinned_on_source' : 'migrate_to_successor',
          target_source_department_id: item.is_running ? null : codeA,
        }
      }
      setDecisionsByWorkItem(initialDecisions)

      if (typeof fetchDepartmentSplitPlans === 'function') {
        const updatedPlans = await fetchDepartmentSplitPlans()
        if (Array.isArray(updatedPlans)) {
          setSplitPlans(
            lockedSourceDepartmentId
              ? updatedPlans.filter((p) => p.source_department_id === lockedSourceDepartmentId)
              : updatedPlans,
          )
        }
      }
      setBanner(
        `Previewed split plan v${plan.plan_version}: ${plan.open_work_inventory.open_count ?? 0} open work items, ${plan.conflicts.length} conflicts detected.`,
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to preview department split.')
    } finally {
      setIsPreviewing(false)
    }
  }

  const handleApplySplit = async () => {
    if (!activePlan) return
    setConfirmApplyOpen(false)
    setError(null)
    setBanner(null)
    setIsApplying(true)
    try {
      const applied = await applyDepartmentSplit(activePlan.id, {
        expected_plan_version: activePlan.plan_version,
        idempotency_key: `ui-split-${activePlan.id}-v${activePlan.plan_version}`,
        work_decisions: Object.values(decisionsByWorkItem),
        retire_source_department: retireSourceDept,
      })
      setActivePlan(applied)
      const isFutureCutover = new Date(applied.effective_at).getTime() > Date.now()
      setBanner(
        isFutureCutover
          ? `Applied split cutover (${applied.plan_status}) scheduled for ${new Date(applied.effective_at).toLocaleString()}. Background workflow worker activation is required at effective time.`
          : `Applied department split (${applied.plan_status}). Future complaints at/after ${new Date(applied.effective_at).toLocaleString()} route via successor rules while historical cases remain preserved.`,
      )
      await onCatalogChanged()
      if (typeof fetchDepartmentSplitPlans === 'function') {
        const updatedPlans = await fetchDepartmentSplitPlans()
        if (Array.isArray(updatedPlans)) {
          setSplitPlans(
            lockedSourceDepartmentId
              ? updatedPlans.filter((p) => p.source_department_id === lockedSourceDepartmentId)
              : updatedPlans,
          )
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to apply department split.')
    } finally {
      setIsApplying(false)
    }
  }

  const hasBlockingSplitConflict = Boolean(
    activePlan?.conflicts.some((c) => c.severity === 'error'),
  )

  return (
    <div className="space-y-5">
      {error && <InlineNotice tone="danger" description={error} />}
      {banner && <InlineNotice tone="success" description={banner} />}

      {(mode === 'both' || mode === 'create') && (
        <section className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-5">
          <div className="border-b border-[var(--ls-divider)] pb-3">
            <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
              Add New Department &amp; Optional AI Employee
            </h3>
            <p className="mt-0.5 text-xs text-[var(--ls-muted)]">
              Register a department from authoritative jurisdictions and categories. AI employee setup can follow independently.
            </p>
          </div>

          <form onSubmit={(e) => void handleCreateDepartment(e)} className="mt-4 space-y-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div>
                <label htmlFor="new-dept-code" className="block text-xs font-medium text-[var(--ls-ink)]">
                  Department Code
                </label>
                <Input
                  id="new-dept-code"
                  type="text"
                  required
                  value={sourceDeptId}
                  onChange={(e) => setSourceDeptId(e.target.value)}
                  placeholder="e.g. DEPT-CIVIC-WORKS"
                  className="mt-1"
                />
              </div>
              <div>
                <label htmlFor="new-dept-name" className="block text-xs font-medium text-[var(--ls-ink)]">
                  Department Name
                </label>
                <Input
                  id="new-dept-name"
                  type="text"
                  required
                  value={deptName}
                  onChange={(e) => setDeptName(e.target.value)}
                  placeholder="Department display name"
                  className="mt-1"
                />
              </div>
              <div>
                <label htmlFor="new-dept-template" className="block text-xs font-medium text-[var(--ls-ink)]">
                  AI Employee Template (Optional)
                </label>
                <Select
                  id="new-dept-template"
                  value={provisionTemplateId}
                  onChange={(e) => setProvisionTemplateId(e.target.value)}
                  className="mt-1"
                >
                  <option value="">None (Configure AI manually later)</option>
                  {templates.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.display_name} ({t.template_key})
                    </option>
                  ))}
                </Select>
              </div>
            </div>

            <div>
              <label htmlFor="new-dept-scope" className="block text-xs font-medium text-[var(--ls-ink)]">
                Service Scope Description
              </label>
              <Input
                id="new-dept-scope"
                type="text"
                required
                value={serviceScope}
                onChange={(e) => setServiceScope(e.target.value)}
                placeholder="Describe the civic mandate and case categories owned by this department"
                className="mt-1"
              />
            </div>

            {provisionTemplateId ? (
              <div className="grid grid-cols-1 gap-3 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-3 sm:grid-cols-2">
                <FormField label="Initial AI Employee Name" htmlFor="new-dept-emp-name">
                  {({ id }) => (
                    <Input
                      id={id}
                      type="text"
                      value={employeeName}
                      onChange={(e) => setEmployeeName(e.target.value)}
                      placeholder={
                        deptName ? `${deptName} AI Coordinator` : 'Department AI Coordinator'
                      }
                    />
                  )}
                </FormField>
                <div className="flex items-end">
                  <label className="flex items-center gap-2 text-xs text-[var(--ls-ink)]">
                    <input
                      type="checkbox"
                      checked={autoPublishEmployee}
                      onChange={(e) => setAutoPublishEmployee(e.target.checked)}
                    />
                    Publish initial v1 revision automatically
                  </label>
                </div>
              </div>
            ) : null}

            <div>
              <p className="text-xs font-medium text-[var(--ls-ink)]">
                Bind Authoritative Jurisdictions
              </p>
              <div className="mt-1.5 flex flex-wrap gap-2">
                {jurisdictions.map((j) => {
                  const active = selectedJurisdictionIds.includes(j.id)
                  return (
                    <button
                      key={j.id}
                      type="button"
                      onClick={() => toggleJurisdiction(j.id)}
                      className={`rounded-[var(--ls-radius-control)] border px-2.5 py-1 text-xs font-medium transition-colors ${
                        active
                          ? 'border-[var(--ls-brand-800)] bg-[var(--ls-brand-800)] text-white'
                          : 'border-[var(--ls-border)] bg-[var(--ls-surface)] text-[var(--ls-ink-secondary)] hover:bg-[var(--ls-hover)]'
                      }`}
                    >
                      {j.name} ({j.jurisdiction_code})
                    </button>
                  )
                })}
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-3 sm:grid-cols-4">
              <FormField label="Initial Category Code" htmlFor="new-cat-code">
                {({ id }) => (
                  <Input
                    id={id}
                    type="text"
                    value={catCode}
                    onChange={(e) => setCatCode(e.target.value)}
                    placeholder="e.g. CAT-CIVIC-01"
                  />
                )}
              </FormField>
              <FormField label="Category Name" htmlFor="new-cat-name">
                {({ id }) => (
                  <Input
                    id={id}
                    type="text"
                    value={catName}
                    onChange={(e) => setCatName(e.target.value)}
                    placeholder="Category label"
                  />
                )}
              </FormField>
              <FormField label="Subcategory" htmlFor="new-cat-sub">
                {({ id }) => (
                  <Input
                    id={id}
                    type="text"
                    value={catSubcategory}
                    onChange={(e) => setCatSubcategory(e.target.value)}
                    placeholder="Subcategory"
                  />
                )}
              </FormField>
              <FormField label="SLA Days" htmlFor="new-cat-sla">
                {({ id }) => (
                  <Input
                    id={id}
                    type="number"
                    min={1}
                    max={90}
                    value={catSlaDays}
                    onChange={(e) => setCatSlaDays(Number(e.target.value) || 5)}
                  />
                )}
              </FormField>
            </div>

            <div className="flex justify-end">
              <Button type="submit" variant="primary" size="sm" disabled={isCreatingDept}>
                {isCreatingDept ? 'Provisioning…' : 'Create Department'}
              </Button>
            </div>
          </form>
        </section>
      )}

      {(mode === 'both' || mode === 'split') && (
        <section className="space-y-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-5">
          <div className="border-b border-[var(--ls-divider)] pb-3">
            <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
              Department Split Planner &amp; Cutover Review
            </h3>
            <p className="mt-0.5 text-xs text-[var(--ls-muted)]">
              Define two explicit successor departments, assign category routing rules and jurisdiction scopes manually, preview open-work conflicts, then schedule or apply.
            </p>
          </div>

          <form onSubmit={(e) => void handlePreviewSplit(e)} className="space-y-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <FormField label="Source Department" htmlFor="split-source-dept">
                {({ id }) => (
                  <Select
                    id={id}
                    value={effectiveSourceDeptId}
                    disabled={Boolean(lockedSourceDepartmentId)}
                    onChange={(e) => {
                      const nextId = e.target.value
                      setSplitSourceDeptId(nextId)
                      const nextDept = departments.find((d) => d.id === nextId)
                      if (nextDept) {
                        setPrevSyncedSourceDeptId(nextDept.id)
                        setSuccessorAJurisdictions(nextDept.jurisdiction_ids)
                        setSuccessorBJurisdictions(nextDept.jurisdiction_ids)
                      }
                      setCategoryMappings({})
                      invalidateSplitPreview()
                    }}
                  >
                    {departments.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.department_name} ({d.source_department_id})
                      </option>
                    ))}
                  </Select>
                )}
              </FormField>
              <FormField label="Effective Date / Time" htmlFor="split-effective-at">
                {({ id }) => (
                  <Input
                    id={id}
                    type="datetime-local"
                    value={effectiveAt}
                    onChange={(e) => {
                      setEffectiveAt(e.target.value)
                      invalidateSplitPreview()
                    }}
                  />
                )}
              </FormField>
            </div>

            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <div className="space-y-2.5 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-3">
                <p className="text-xs font-semibold text-[var(--ls-ink)]">Successor Department A</p>
                <Input
                  type="text"
                  aria-label="Successor A code"
                  placeholder="Code (e.g. DEPT-DIV-A)"
                  value={successorACode}
                  onChange={(e) => {
                    setSuccessorACode(e.target.value)
                    invalidateSplitPreview()
                  }}
                />
                <Input
                  type="text"
                  aria-label="Successor A name"
                  placeholder="Department name"
                  value={successorAName}
                  onChange={(e) => {
                    setSuccessorAName(e.target.value)
                    invalidateSplitPreview()
                  }}
                />
                <Input
                  type="text"
                  aria-label="Successor A scope"
                  placeholder="Service scope description"
                  value={successorAScope}
                  onChange={(e) => {
                    setSuccessorAScope(e.target.value)
                    invalidateSplitPreview()
                  }}
                />
                <div className="pt-1">
                  <div className="mb-1 text-[11px] font-medium text-[var(--ls-muted)]">
                    Successor A jurisdictions ({successorAJurisdictions.length} selected)
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {jurisdictions
                      .filter((j) => !sourceDept || sourceDept.jurisdiction_ids.includes(j.id))
                      .map((j) => (
                        <button
                          key={j.id}
                          type="button"
                          onClick={() => toggleSuccessorJurisdiction('A', j.id)}
                          className={`rounded border px-2 py-0.5 text-[11px] ${
                            successorAJurisdictions.includes(j.id)
                              ? 'border-[var(--ls-brand-800)] bg-[var(--ls-brand-800)] text-white'
                              : 'border-[var(--ls-border)] bg-[var(--ls-surface)] text-[var(--ls-ink-secondary)]'
                          }`}
                        >
                          {j.name}
                        </button>
                      ))}
                  </div>
                </div>
              </div>

              <div className="space-y-2.5 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-3">
                <p className="text-xs font-semibold text-[var(--ls-ink)]">Successor Department B</p>
                <Input
                  type="text"
                  aria-label="Successor B code"
                  placeholder="Code (e.g. DEPT-DIV-B)"
                  value={successorBCode}
                  onChange={(e) => {
                    setSuccessorBCode(e.target.value)
                    invalidateSplitPreview()
                  }}
                />
                <Input
                  type="text"
                  aria-label="Successor B name"
                  placeholder="Department name"
                  value={successorBName}
                  onChange={(e) => {
                    setSuccessorBName(e.target.value)
                    invalidateSplitPreview()
                  }}
                />
                <Input
                  type="text"
                  aria-label="Successor B scope"
                  placeholder="Service scope description"
                  value={successorBScope}
                  onChange={(e) => {
                    setSuccessorBScope(e.target.value)
                    invalidateSplitPreview()
                  }}
                />
                <div className="pt-1">
                  <div className="mb-1 text-[11px] font-medium text-[var(--ls-muted)]">
                    Successor B jurisdictions ({successorBJurisdictions.length} selected)
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {jurisdictions
                      .filter((j) => !sourceDept || sourceDept.jurisdiction_ids.includes(j.id))
                      .map((j) => (
                        <button
                          key={j.id}
                          type="button"
                          onClick={() => toggleSuccessorJurisdiction('B', j.id)}
                          className={`rounded border px-2 py-0.5 text-[11px] ${
                            successorBJurisdictions.includes(j.id)
                              ? 'border-[var(--ls-brand-800)] bg-[var(--ls-brand-800)] text-white'
                              : 'border-[var(--ls-border)] bg-[var(--ls-surface)] text-[var(--ls-ink-secondary)]'
                          }`}
                        >
                          {j.name}
                        </button>
                      ))}
                  </div>
                </div>
              </div>
            </div>

            {sourceCategories.length > 0 && (
              <div className="space-y-2 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-3">
                <div className="text-xs font-semibold text-[var(--ls-ink)]">
                  Explicit Category Routing Rules ({sourceCategories.length})
                </div>
                <p className="text-[11px] text-[var(--ls-muted)]">
                  Choose the explicit destination successor for each existing category. Changing mappings invalidates the previous preview.
                </p>
                <div className="divide-y divide-[var(--ls-divider)]">
                  {sourceCategories.map((cat) => (
                    <div
                      key={cat.category_id}
                      className="flex flex-wrap items-center justify-between gap-2 py-2 text-xs"
                    >
                      <div>
                        <span className="font-medium text-[var(--ls-ink)]">{cat.category_name}</span>{' '}
                        <code className="font-mono text-[11px] text-[var(--ls-muted)]">
                          {cat.category_id}
                        </code>
                      </div>
                      <Select
                        aria-label={`Route ${cat.category_name} to successor`}
                        value={categoryMappings[cat.category_id] ?? ''}
                        onChange={(e) => {
                          setCategoryMappings((prev) => ({
                            ...prev,
                            [cat.category_id]: e.target.value as 'A' | 'B' | '',
                          }))
                          invalidateSplitPreview()
                        }}
                        className="w-auto min-w-[200px]"
                      >
                        <option value="">Select destination successor…</option>
                        <option value="A">
                          {successorAName.trim() || successorACode.trim() || 'Successor A'}
                        </option>
                        <option value="B">
                          {successorBName.trim() || successorBCode.trim() || 'Successor B'}
                        </option>
                      </Select>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="flex justify-end">
              <Button type="submit" variant="secondary" size="sm" disabled={isPreviewing}>
                {isPreviewing ? 'Analyzing Split…' : 'Preview Split Impact'}
              </Button>
            </div>
          </form>

          {activePlan ? (
            <div className="space-y-3 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-4 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="font-semibold text-[var(--ls-ink)]">
                    Split Plan v{activePlan.plan_version}
                  </span>
                  <StatusBadge
                    label={activePlan.plan_status}
                    tone={
                      activePlan.plan_status === 'APPLIED'
                        ? 'success'
                        : activePlan.plan_status === 'VALIDATED'
                          ? 'warning'
                          : activePlan.plan_status === 'FAILED'
                            ? 'danger'
                            : 'info'
                    }
                  />
                </div>
                <span className="ls-tabular text-[var(--ls-muted)]">
                  Open Work: {activePlan.open_work_inventory.open_count ?? 0} (Queued{' '}
                  {activePlan.open_work_inventory.queued_count ?? 0} · Running{' '}
                  {activePlan.open_work_inventory.running_count ?? 0})
                </span>
              </div>

              {activePlan.conflicts.length > 0 ? (
                <div className="space-y-1">
                  <p className="font-semibold text-[var(--ls-ink)]">Detected Conflicts &amp; Warnings</p>
                  {activePlan.conflicts.map((c, idx) => (
                    <div
                      key={`${c.code}-${idx}`}
                      className={`rounded border px-2.5 py-1.5 ${
                        c.severity === 'error'
                          ? 'border-[var(--ls-state-danger-border)] bg-[var(--ls-state-danger-bg)] text-[var(--ls-state-danger-fg)]'
                          : 'border-[var(--ls-state-warning-border)] bg-[var(--ls-state-warning-bg)] text-[var(--ls-state-warning-fg)]'
                      }`}
                    >
                      <strong>[{c.code}]</strong> {c.message}
                    </div>
                  ))}
                </div>
              ) : null}

              {(activePlan.open_work_inventory.items ?? []).length > 0 ? (
                <div className="space-y-1.5">
                  <p className="font-semibold text-[var(--ls-ink)]">
                    Open AI Work Items ({activePlan.open_work_inventory.items?.length ?? 0})
                  </p>
                  {(activePlan.open_work_inventory.items ?? []).map((item) => {
                    const decision = decisionsByWorkItem[item.work_item_id]
                    return (
                      <div
                        key={item.work_item_id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--ls-divider)] bg-[var(--ls-surface)] px-2.5 py-2"
                      >
                        <div>
                          <span className="font-mono font-semibold text-[var(--ls-ink)]">
                            {item.work_item_id.slice(0, 8)}
                          </span>{' '}
                          · {item.status} {item.is_running ? '(In-flight — pinned)' : ''}
                        </div>
                        <div className="flex items-center gap-2">
                          <select
                            aria-label={`Migration action for ${item.work_item_id}`}
                            value={decision?.action ?? 'keep_pinned_on_source'}
                            disabled={item.is_running}
                            onChange={(e) =>
                              setDecisionsByWorkItem((prev) => ({
                                ...prev,
                                [item.work_item_id]: {
                                  work_item_id: item.work_item_id,
                                  action: e.target.value as WorkItemMigrationDecision['action'],
                                  target_source_department_id:
                                    e.target.value === 'migrate_to_successor'
                                      ? decision?.target_source_department_id ||
                                        successorACode.trim().toUpperCase()
                                      : null,
                                },
                              }))
                            }
                            className="rounded border border-[var(--ls-border)] bg-[var(--ls-surface)] px-2 py-1 text-xs"
                          >
                            <option value="keep_pinned_on_source">Keep pinned on source</option>
                            <option value="migrate_to_successor">Migrate to successor</option>
                            <option value="cancel">Cancel pending item</option>
                          </select>
                          {decision?.action === 'migrate_to_successor' ? (
                            <select
                              aria-label={`Target successor for ${item.work_item_id}`}
                              value={
                                decision.target_source_department_id ||
                                successorACode.trim().toUpperCase()
                              }
                              onChange={(e) =>
                                setDecisionsByWorkItem((prev) => ({
                                  ...prev,
                                  [item.work_item_id]: {
                                    ...decision,
                                    target_source_department_id: e.target.value,
                                  },
                                }))
                              }
                              className="rounded border border-[var(--ls-border)] bg-[var(--ls-surface)] px-2 py-1 text-xs"
                            >
                              <option value={successorACode.trim().toUpperCase()}>
                                {successorACode.trim().toUpperCase()}
                              </option>
                              <option value={successorBCode.trim().toUpperCase()}>
                                {successorBCode.trim().toUpperCase()}
                              </option>
                            </select>
                          ) : null}
                        </div>
                      </div>
                    )
                  })}
                </div>
              ) : null}

              <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
                <label className="flex items-center gap-2 text-xs text-[var(--ls-ink)]">
                  <input
                    type="checkbox"
                    checked={retireSourceDept}
                    onChange={(e) => setRetireSourceDept(e.target.checked)}
                  />
                  Retire source department once effective cutover completes
                </label>

                <Button
                  type="button"
                  variant="danger"
                  size="sm"
                  disabled={isApplying || hasBlockingSplitConflict}
                  onClick={() => setConfirmApplyOpen(true)}
                >
                  {isApplying ? 'Applying Split…' : 'Apply Reviewed Split'}
                </Button>
              </div>
            </div>
          ) : null}

          {splitPlans.length > 0 ? (
            <div className="border-t border-[var(--ls-divider)] pt-3 text-xs">
              <p className="mb-1.5 font-semibold text-[var(--ls-ink)]">
                Saved &amp; Recent Split Plans ({splitPlans.length})
              </p>
              <div className="space-y-1">
                {splitPlans.slice(0, 5).map((plan) => (
                  <div
                    key={plan.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] px-2.5 py-1.5"
                  >
                    <span>
                      <strong>{plan.source_department_name}</strong> →{' '}
                      {plan.successors.map((s) => s.department_name).join(' + ')} (
                      <span className="font-mono">{plan.plan_status}</span>)
                    </span>
                    <span className="ls-tabular text-[var(--ls-muted)]">
                      Effective {new Date(plan.effective_at).toLocaleString()}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          ) : null}
        </section>
      )}

      <ConfirmDialog
        open={confirmApplyOpen}
        onClose={() => setConfirmApplyOpen(false)}
        onConfirm={() => void handleApplySplit()}
        title="Confirm Department Split Cutover"
        description={`Apply reviewed split plan v${activePlan?.plan_version ?? 1} for ${sourceDept?.department_name || 'source department'} creating ${successorACode.trim().toUpperCase()} and ${successorBCode.trim().toUpperCase()} effective ${new Date(effectiveAt).toLocaleString()}?`}
        confirmLabel={isApplying ? 'Applying…' : 'Confirm Split'}
        confirmVariant="danger"
        loading={isApplying}
      />
    </div>
  )
}
