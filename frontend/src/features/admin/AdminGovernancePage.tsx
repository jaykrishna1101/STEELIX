import React, { useCallback, useEffect, useState } from 'react'
import { WorkspaceShell } from '../../components/WorkspaceShell'
import {
  Button,
  ConfirmDialog,
  ContextualSelector,
  DataTable,
  FormField,
  InlineNotice,
  Input,
  Select,
  StatusBadge,
  type DataTableColumn,
} from '../../components/ui'
import { AccessHierarchyMatrix } from '../access-hierarchy/AccessHierarchyMatrix'
import { fetchPermissionMatrix } from '../access-hierarchy/api'
import type { RolePermissionMatrixResponse } from '../access-hierarchy/types'
import { navigateSpa } from '../ai-support/tourEngine'
import { addSuppression, fetchSuppressions } from '../notifications/api'
import type { SuppressionListResponse, SuppressionRecord } from '../notifications/types'
import { RetentionPolicyDashboard } from '../retention-policies/RetentionPolicyDashboard'
import { fetchLegalHolds, fetchRetentionPolicies, placeLegalHold } from '../retention-policies/api'
import type {
  LegalHoldListResponse,
  LegalHoldRecord,
  RetentionPoliciesListResponse,
} from '../retention-policies/types'
import { AdminAuthStateView } from './AdminAuthGate'
import { getAdminNavItems } from './adminNav'
import { normalizeGovernanceView, type GovernanceViewKey } from './adminViewUtils'
import { useAdminSessionGate } from './useAdminSessionGate'

export type { GovernanceViewKey }

export interface AdminGovernancePageProps {
  initialView?: string | null
}

export const AdminGovernancePage: React.FC<AdminGovernancePageProps> = ({
  initialView = 'permissions',
}) => {
  const auth = useAdminSessionGate()
  const [prevInitialView, setPrevInitialView] = useState(initialView)
  const [activeView, setActiveView] = useState<GovernanceViewKey>(() =>
    normalizeGovernanceView(initialView),
  )

  if (prevInitialView !== initialView) {
    setPrevInitialView(initialView)
    setActiveView(normalizeGovernanceView(initialView))
  }

  const [matrix, setMatrix] = useState<RolePermissionMatrixResponse | null>(null)
  const [matrixError, setMatrixError] = useState<string | null>(null)

  const [retention, setRetention] = useState<RetentionPoliciesListResponse | null>(null)
  const [retentionError, setRetentionError] = useState<string | null>(null)

  const [holds, setHolds] = useState<LegalHoldListResponse | null>(null)
  const [holdsError, setHoldsError] = useState<string | null>(null)
  const [holdGrievanceId, setHoldGrievanceId] = useState('')
  const [holdAttachmentId, setHoldAttachmentId] = useState('')
  const [holdReason, setHoldReason] = useState('')
  const [holdBusy, setHoldBusy] = useState(false)
  const [holdNotice, setHoldNotice] = useState<string | null>(null)
  const [releaseCandidate, setReleaseCandidate] = useState<LegalHoldRecord | null>(null)

  const [suppressions, setSuppressions] = useState<SuppressionListResponse | null>(null)
  const [suppError, setSuppError] = useState<string | null>(null)
  const [suppEmail, setSuppEmail] = useState('')
  const [suppReason, setSuppReason] = useState('')
  const [suppBusy, setSuppBusy] = useState(false)
  const [suppNotice, setSuppNotice] = useState<string | null>(null)

  const loadPermissions = useCallback(async () => {
    if (auth.status !== 'authorized') return
    setMatrixError(null)
    try {
      const res = await fetchPermissionMatrix()
      setMatrix(res)
    } catch (err) {
      setMatrixError(err instanceof Error ? err.message : 'Unable to load permission matrix.')
    }
  }, [auth.status])

  const loadRetention = useCallback(async () => {
    if (auth.status !== 'authorized') return
    setRetentionError(null)
    try {
      const res = await fetchRetentionPolicies()
      setRetention(res)
    } catch (err) {
      setRetentionError(err instanceof Error ? err.message : 'Unable to load retention policies.')
    }
  }, [auth.status])

  const loadHolds = useCallback(async () => {
    if (auth.status !== 'authorized') return
    setHoldsError(null)
    try {
      const res = await fetchLegalHolds(true)
      setHolds(res)
    } catch (err) {
      setHoldsError(err instanceof Error ? err.message : 'Unable to load persisted legal holds.')
    }
  }, [auth.status])

  const loadSuppressions = useCallback(async () => {
    if (auth.status !== 'authorized') return
    setSuppError(null)
    try {
      const res = await fetchSuppressions()
      setSuppressions(res)
    } catch (err) {
      setSuppError(
        err instanceof Error ? err.message : 'Unable to load notification suppression entries.',
      )
    }
  }, [auth.status])

  useEffect(() => {
    if (auth.status !== 'authorized') return
    const timer = window.setTimeout(() => {
      if (activeView === 'permissions') void loadPermissions()
      if (activeView === 'retention') void loadRetention()
      if (activeView === 'holds') void loadHolds()
      if (activeView === 'suppressions') void loadSuppressions()
    }, 0)
    return () => {
      window.clearTimeout(timer)
    }
  }, [activeView, auth.status, loadHolds, loadPermissions, loadRetention, loadSuppressions])

  const handlePlaceHold = async (e: React.FormEvent) => {
    e.preventDefault()
    setHoldBusy(true)
    setHoldsError(null)
    setHoldNotice(null)
    try {
      const res = await placeLegalHold({
        grievance_id: holdGrievanceId.trim(),
        attachment_id: holdAttachmentId.trim() || null,
        hold_reason: holdReason.trim(),
        is_active: true,
      })
      setHoldGrievanceId('')
      setHoldAttachmentId('')
      setHoldReason('')
      setHoldNotice(
        `Placed active legal hold ${res.hold_id.slice(0, 8)} on grievance ${res.grievance_id}.`,
      )
      await loadHolds()
    } catch (err) {
      setHoldsError(err instanceof Error ? err.message : 'Unable to place legal hold.')
    } finally {
      setHoldBusy(false)
    }
  }

  const handleConfirmReleaseHold = async () => {
    if (!releaseCandidate) return
    const target = releaseCandidate
    setReleaseCandidate(null)
    setHoldBusy(true)
    setHoldsError(null)
    setHoldNotice(null)
    try {
      await placeLegalHold({
        grievance_id: target.grievance_id,
        attachment_id: target.attachment_id ?? null,
        hold_id: target.id,
        hold_reason: 'Released by administrator via Governance workspace',
        is_active: false,
      })
      setHoldNotice(`Released active legal hold for grievance ${target.grievance_id}.`)
      await loadHolds()
    } catch (err) {
      setHoldsError(err instanceof Error ? err.message : 'Unable to release legal hold.')
    } finally {
      setHoldBusy(false)
    }
  }

  const handleAddSuppression = async (e: React.FormEvent) => {
    e.preventDefault()
    setSuppBusy(true)
    setSuppError(null)
    setSuppNotice(null)
    try {
      const res = await addSuppression({
        email: suppEmail.trim(),
        reason: suppReason.trim(),
      })
      setSuppEmail('')
      setSuppReason('')
      setSuppNotice(`Registered suppression for ${res.email} (${res.storage_mode}).`)
      await loadSuppressions()
    } catch (err) {
      setSuppError(err instanceof Error ? err.message : 'Unable to register suppression entry.')
    } finally {
      setSuppBusy(false)
    }
  }

  if (auth.status !== 'authorized') {
    return <AdminAuthStateView auth={auth} />
  }

  const holdColumns: DataTableColumn<LegalHoldRecord>[] = [
    {
      id: 'grievance',
      header: 'Grievance',
      renderCell: (h) => (
        <div>
          <div className="font-mono text-xs font-medium text-[var(--ls-ink)]">
            {h.tracking_ref || h.grievance_id}
          </div>
          {h.tracking_ref && (
            <div className="font-mono text-[10px] text-[var(--ls-muted)]">{h.grievance_id}</div>
          )}
        </div>
      ),
    },
    {
      id: 'reason',
      header: 'Reason',
      renderCell: (h) => <span className="text-xs text-[var(--ls-ink)]">{h.hold_reason}</span>,
    },
    {
      id: 'state',
      header: 'State',
      renderCell: (h) => (
        <StatusBadge label={h.is_active ? 'Active Hold' : 'Released'} tone={h.is_active ? 'warning' : 'neutral'} />
      ),
    },
    {
      id: 'action',
      header: 'Action',
      align: 'right',
      renderCell: (h) =>
        h.is_active ? (
          <Button
            variant="secondary"
            size="sm"
            disabled={holdBusy}
            onClick={() => setReleaseCandidate(h)}
          >
            Release hold
          </Button>
        ) : (
          <span className="text-[11px] text-[var(--ls-muted)]">
            {h.released_at ? new Date(h.released_at).toLocaleDateString() : 'Released'}
          </span>
        ),
    },
  ]

  const suppressionColumns: DataTableColumn<SuppressionRecord>[] = [
    {
      id: 'email',
      header: 'Recipient Email',
      renderCell: (s) => <span className="font-mono text-xs text-[var(--ls-ink)]">{s.email}</span>,
    },
    {
      id: 'reason',
      header: 'Suppression Reason',
      renderCell: (s) => <span className="text-xs text-[var(--ls-muted)]">{s.reason}</span>,
    },
    {
      id: 'created',
      header: 'Recorded',
      renderCell: (s) => (
        <span className="text-xs ls-tabular text-[var(--ls-muted)]">
          {new Date(s.created_at).toLocaleString()}
        </span>
      ),
    },
  ]

  return (
    <WorkspaceShell
      workspaceLabel="LokSuno Administration"
      navAriaLabel="Administration navigation"
      navItems={getAdminNavItems('/admin/governance')}
      title="Governance"
      subtitle="Role policy hierarchy, effective access checks, data retention, legal holds, and notification suppressions."
      userLabel={auth.email}
      onSignOut={() => void auth.signOutToLogin()}
      showEmergencyCall={false}
    >
      <div className="space-y-4">
        <ContextualSelector
          label="Governance views"
          mode="segmented"
          value={activeView}
          onChange={(next) => {
            const view = next as GovernanceViewKey
            setActiveView(view)
            navigateSpa(`/admin/governance?view=${view}`)
          }}
          options={[
            { value: 'permissions', label: 'Permissions' },
            { value: 'retention', label: 'Data retention' },
            { value: 'holds', label: 'Legal holds' },
            { value: 'suppressions', label: 'Notification suppressions' },
          ]}
        />

        {activeView === 'permissions' && (
          <div className="space-y-3">
            {matrixError && <InlineNotice tone="danger" description={matrixError} />}
            <AccessHierarchyMatrix matrix={matrix} />
          </div>
        )}

        {activeView === 'retention' && (
          <div className="space-y-3">
            {retentionError && <InlineNotice tone="danger" description={retentionError} />}
            <RetentionPolicyDashboard initialData={retention} onChanged={loadRetention} />
          </div>
        )}

        {activeView === 'holds' && (
          <div className="space-y-4">
            {holdsError && <InlineNotice tone="danger" description={holdsError} />}
            {holdNotice && <InlineNotice tone="success" description={holdNotice} />}

            <section className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-5">
              <h2 className="text-sm font-semibold text-[var(--ls-ink)]">Place Legal Hold</h2>
              <p className="mt-0.5 text-xs text-[var(--ls-muted)]">
                Protects all grievance attachments and lifecycle resolution/dispute evidence from automated soft-deletion or expired staged cleanup. Full grievance browsing remains restricted to active case-handling staff; enter a Grievance UUID directly or quick-fill from an authorized persisted hold record below.
              </p>
              {(holds?.items?.length ?? 0) > 0 && (
                <div className="mt-3">
                  <FormField
                    label="Quick-fill from existing hold record"
                    htmlFor="hold-quick-fill"
                  >
                    {({ id }) => (
                      <Select
                        id={id}
                        value=""
                        onChange={(e) => {
                          const picked = holds?.items.find((item) => item.id === e.target.value)
                          if (!picked) return
                          setHoldGrievanceId(picked.grievance_id)
                          setHoldAttachmentId(picked.attachment_id ?? '')
                        }}
                      >
                        <option value="">Select a previously recorded case…</option>
                        {holds?.items.map((item) => (
                          <option key={item.id} value={item.id}>
                            {(item.tracking_ref ?? item.grievance_id.slice(0, 8))} · {item.grievance_id}
                            {item.is_active ? ' (Active)' : ' (Released)'}
                          </option>
                        ))}
                      </Select>
                    )}
                  </FormField>
                </div>
              )}
              <form
                onSubmit={(e) => void handlePlaceHold(e)}
                className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3"
              >
                <FormField label="Grievance UUID" htmlFor="hold-grievance-id" required>
                  {({ id }) => (
                    <Input
                      id={id}
                      required
                      value={holdGrievanceId}
                      onChange={(e) => setHoldGrievanceId(e.target.value)}
                      placeholder="UUID of grievance"
                    />
                  )}
                </FormField>
                <FormField label="Attachment UUID (Optional)" htmlFor="hold-attachment-id">
                  {({ id }) => (
                    <Input
                      id={id}
                      value={holdAttachmentId}
                      onChange={(e) => setHoldAttachmentId(e.target.value)}
                      placeholder="Optional attachment UUID"
                    />
                  )}
                </FormField>
                <FormField label="Hold Reason" htmlFor="hold-reason" required>
                  {({ id }) => (
                    <Input
                      id={id}
                      required
                      minLength={5}
                      value={holdReason}
                      onChange={(e) => setHoldReason(e.target.value)}
                      placeholder="Formal inquiry / Lokayukta hold"
                    />
                  )}
                </FormField>
                <div className="sm:col-span-3 flex justify-end">
                  <Button type="submit" variant="primary" size="sm" disabled={holdBusy}>
                    {holdBusy ? 'Placing hold…' : 'Place Legal Hold'}
                  </Button>
                </div>
              </form>
            </section>

            <DataTable<LegalHoldRecord>
              ariaLabel="Persisted legal holds"
              columns={holdColumns}
              rows={holds?.items ?? []}
              getRowKey={(h) => h.id}
              emptyState={
                <p className="p-6 text-center text-xs text-[var(--ls-muted)]">
                  No persisted legal holds recorded.
                </p>
              }
            />
          </div>
        )}

        {activeView === 'suppressions' && (
          <div className="space-y-4">
            {suppError && <InlineNotice tone="danger" description={suppError} />}
            {suppNotice && <InlineNotice tone="success" description={suppNotice} />}

            <section className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-5">
              <h2 className="text-sm font-semibold text-[var(--ls-ink)]">
                Add Notification Suppression
              </h2>
              <p className="mt-0.5 text-xs text-[var(--ls-muted)]">
                Suppresses outbound SMTP notifications to bounced or unsubscribed addresses without altering departmental Gmail access.
              </p>
              <form
                onSubmit={(e) => void handleAddSuppression(e)}
                className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3"
              >
                <FormField label="Recipient Email" htmlFor="supp-email" required>
                  {({ id }) => (
                    <Input
                      id={id}
                      type="email"
                      required
                      value={suppEmail}
                      onChange={(e) => setSuppEmail(e.target.value)}
                      placeholder="recipient@example.com"
                    />
                  )}
                </FormField>
                <FormField label="Reason" htmlFor="supp-reason" required className="sm:col-span-2">
                  {({ id }) => (
                    <Input
                      id={id}
                      required
                      minLength={3}
                      value={suppReason}
                      onChange={(e) => setSuppReason(e.target.value)}
                      placeholder="Hard bounce / citizen opt-out"
                    />
                  )}
                </FormField>
                <div className="sm:col-span-3 flex justify-end">
                  <Button type="submit" variant="primary" size="sm" disabled={suppBusy}>
                    {suppBusy ? 'Saving…' : 'Register Suppression'}
                  </Button>
                </div>
              </form>
            </section>

            <DataTable<SuppressionRecord>
              ariaLabel="Notification suppressions"
              columns={suppressionColumns}
              rows={suppressions?.items ?? []}
              getRowKey={(s) => s.email}
              emptyState={
                <p className="p-6 text-center text-xs text-[var(--ls-muted)]">
                  No suppressed notification recipients recorded.
                </p>
              }
            />
          </div>
        )}
      </div>

      <ConfirmDialog
        open={Boolean(releaseCandidate)}
        onClose={() => setReleaseCandidate(null)}
        onConfirm={() => void handleConfirmReleaseHold()}
        title="Release Legal Hold"
        description={
          releaseCandidate
            ? `Release active legal hold for grievance ${releaseCandidate.tracking_ref || releaseCandidate.grievance_id}? Expired records may subsequently become eligible for scheduled retention or staged cleanup.`
            : ''
        }
        confirmLabel="Confirm Release"
        confirmVariant="danger"
        loading={holdBusy}
      />
    </WorkspaceShell>
  )
}

