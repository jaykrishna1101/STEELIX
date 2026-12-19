import React, { useState } from 'react'
import { Button, InlineNotice, Input, StatusBadge } from '../../components/ui'
import { useLocale } from '../../i18n/localeContextState'
import type { AccessCheckResponse, RolePermissionMatrixResponse, UserTier } from './types'

interface AccessHierarchyMatrixProps {
  matrix: RolePermissionMatrixResponse | null
  onClose?: () => void
}

export const AccessHierarchyMatrix: React.FC<AccessHierarchyMatrixProps> = ({
  matrix,
  onClose,
}) => {
  const { t } = useLocale()
  const [activeTier, setActiveTier] = useState<UserTier>('officer')
  const [testPerm, setTestPerm] = useState('grievance:view_dept')
  const [checkResult, setCheckResult] = useState<AccessCheckResponse | null>(null)
  const [checkError, setCheckError] = useState<string | null>(null)
  const [isChecking, setIsChecking] = useState(false)

  const handleRunCheck = async () => {
    if (!testPerm.trim()) return
    setIsChecking(true)
    setCheckError(null)
    try {
      const { checkAccessPermission } = await import('./api')
      const res = await checkAccessPermission({ permission_code: testPerm.trim() })
      setCheckResult(res)
    } catch (err) {
      setCheckResult(null)
      setCheckError(err instanceof Error ? err.message : 'Unable to evaluate effective access.')
    } finally {
      setIsChecking(false)
    }
  }

  if (!matrix) {
    return (
      <div className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4 text-sm text-[var(--ls-muted)]">
        {t('access.noMatrix')}
      </div>
    )
  }

  const selectedTier = matrix.tiers.find((tier) => tier.role === activeTier) || matrix.tiers[0]

  return (
    <div
      data-testid="access-hierarchy-matrix"
      className="w-full space-y-5 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ls-divider)] pb-3">
        <div>
          <h2 className="text-base font-semibold text-[var(--ls-ink)]">
            {t('access.matrixTitle')}
          </h2>
          <p className="text-xs text-[var(--ls-muted)]">{t('access.matrixSubtitle')}</p>
        </div>
        {onClose && (
          <Button variant="ghost" size="sm" onClick={onClose}>
            {t('common.close')}
          </Button>
        )}
      </div>

      {/* Tier selector cards (reference hierarchy policy — non-editable) */}
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        {matrix.tiers.map((tier) => (
          <button
            key={tier.role}
            type="button"
            onClick={() => setActiveTier(tier.role)}
            className={`rounded-[var(--ls-radius-panel)] border p-3 text-left text-xs transition-colors ${
              activeTier === tier.role
                ? 'border-[var(--ls-brand-800)] bg-[var(--ls-brand-50)] text-[var(--ls-brand-800)] font-semibold'
                : 'border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] text-[var(--ls-ink-secondary)] hover:bg-[var(--ls-hover)]'
            }`}
          >
            <div className="font-mono text-[10px] uppercase tracking-wider text-[var(--ls-muted)]">
              Tier {tier.tier_level}
            </div>
            <div className="mt-0.5 capitalize text-[var(--ls-ink)]">{tier.display_title}</div>
            <div className="mt-0.5 text-[11px] font-normal text-[var(--ls-muted)]">
              {tier.permissions.length} {t('access.permissionsCountLabel')}
            </div>
          </button>
        ))}
      </div>

      {/* Selected Tier Permissions */}
      <div className="space-y-2">
        <h3 className="text-xs font-semibold text-[var(--ls-ink)]">
          {t('access.grantedPermissionsTitle')} ({selectedTier.display_title})
        </h3>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {selectedTier.permissions.map((p) => (
            <div
              key={p.permission_code}
              className="space-y-1 rounded-[var(--ls-radius-control)] border border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] p-2.5"
            >
              <div className="flex items-center justify-between gap-2">
                <code className="font-mono text-[11px] font-semibold text-[var(--ls-ink)]">
                  {p.permission_code}
                </code>
                <StatusBadge label={p.category} tone="neutral" />
              </div>
              <p className="text-[11px] text-[var(--ls-muted)]">{p.description}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Live Access Evaluator (Caller Effective Access Check) */}
      <div className="space-y-2.5 border-t border-[var(--ls-divider)] pt-4">
        <div>
          <h3 className="text-xs font-semibold text-[var(--ls-ink)]">
            {t('access.evaluatorTitle')}
          </h3>
          <p className="text-[11px] text-[var(--ls-muted)]">
            Evaluates effective staff-assignment permissions held by your current signed-in session without mutating roles. Manage user staff scopes under People.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <Input
            type="text"
            aria-label="Permission Code"
            value={testPerm}
            onChange={(e) => setTestPerm(e.target.value)}
            placeholder="e.g. grievance:view_dept"
            className="min-w-[220px] flex-1 font-mono text-xs"
          />
          <Button
            variant="primary"
            size="sm"
            disabled={isChecking}
            onClick={() => void handleRunCheck()}
          >
            {isChecking ? 'Checking…' : t('access.checkButton')}
          </Button>
        </div>

        {checkError && <InlineNotice tone="danger" description={checkError} />}

        {checkResult && (
          <div
            className={`flex flex-wrap items-center justify-between gap-2 rounded-[var(--ls-radius-control)] border px-3 py-2 text-xs ${
              checkResult.is_allowed
                ? 'border-[var(--ls-state-success-border)] bg-[var(--ls-state-success-bg)] text-[var(--ls-state-success-fg)]'
                : 'border-[var(--ls-state-danger-border)] bg-[var(--ls-state-danger-bg)] text-[var(--ls-state-danger-fg)]'
            }`}
          >
            <span>
              {checkResult.is_allowed ? 'ALLOWED' : 'DENIED'} — {checkResult.reason}
            </span>
            <StatusBadge label={checkResult.effective_role} tone="neutral" />
          </div>
        )}
      </div>
    </div>
  )
}
