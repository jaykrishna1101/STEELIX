/*
 * Adapted from OpenMausBot / Ylar (src/components/bot-settings/ToolSelectionCard.tsx)
 * Copyright 2026 Milind Soni and OpenMausBot contributors — Apache License 2.0.
 */

import { StatusBadge } from '../../../components/ui'
import type { PermissionMode, ToolCatalogItem, ToolGrantInput } from '../types'

interface ToolSelectionCardProps {
  tools: ToolCatalogItem[]
  grants: ToolGrantInput[]
  approvalTools: string[]
  onChange: (nextGrants: ToolGrantInput[]) => void
}

const MODES: Array<{ value: PermissionMode; label: string }> = [
  { value: 'allow', label: 'Allow' },
  { value: 'require_approval', label: 'Require Approval' },
  { value: 'deny', label: 'Deny' },
]

const UNAVAILABLE_RUNTIME_TOOLS = new Set(['recommend_triage'])

export function ToolSelectionCard({
  tools,
  grants,
  approvalTools,
  onChange,
}: ToolSelectionCardProps) {
  const grantMap = new Map(grants.map((g) => [g.tool_name, g]))
  const approvalSet = new Set(approvalTools)

  const handleModeChange = (tool: ToolCatalogItem, nextMode: PermissionMode) => {
    const existing = grantMap.get(tool.tool_name)
    const nextList = grants.filter((g) => g.tool_name !== tool.tool_name)
    nextList.push({
      tool_name: tool.tool_name,
      permission_mode: nextMode,
      scope_patterns: existing?.scope_patterns ?? [],
      constraints: existing?.constraints ?? {},
    })
    nextList.sort((a, b) => a.tool_name.localeCompare(b.tool_name))
    onChange(nextList)
  }

  const handleClearGrant = (toolName: string) => {
    onChange(grants.filter((g) => g.tool_name !== toolName))
  }

  const handleScopeChange = (tool: ToolCatalogItem, rawValue: string) => {
    const existing = grantMap.get(tool.tool_name) ?? {
      tool_name: tool.tool_name,
      permission_mode: tool.requires_human_approval ? ('require_approval' as const) : ('allow' as const),
      scope_patterns: [],
      constraints: {},
    }
    const patterns = rawValue
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
    const nextList = grants.filter((g) => g.tool_name !== tool.tool_name)
    nextList.push({
      ...existing,
      scope_patterns: patterns,
    })
    nextList.sort((a, b) => a.tool_name.localeCompare(b.tool_name))
    onChange(nextList)
  }

  return (
    <div className="space-y-2.5">
      {tools.map((tool) => {
        const current = grantMap.get(tool.tool_name)
        const hasExplicitGrant = Boolean(current)
        const activeMode = current?.permission_mode ?? 'deny'
        const isHighRiskUnapproved =
          activeMode === 'allow' &&
          tool.requires_human_approval &&
          !approvalSet.has(tool.tool_name)
        const isRuntimeUnavailable = UNAVAILABLE_RUNTIME_TOOLS.has(tool.tool_name)

        return (
          <div
            key={tool.tool_name}
            className="rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-3"
          >
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-medium text-[var(--ls-ink)]">
                    {tool.display_name}
                  </span>
                  <code className="rounded bg-[var(--ls-surface-subtle)] px-1.5 py-0.5 font-mono text-[11px] text-[var(--ls-ink-secondary)]">
                    {tool.tool_name}
                  </code>
                  <StatusBadge
                    label={`${tool.risk_tier} risk`}
                    tone={
                      tool.risk_tier === 'high'
                        ? 'warning'
                        : tool.risk_tier === 'medium'
                          ? 'neutral'
                          : 'success'
                    }
                  />
                  {tool.requires_human_approval && (
                    <StatusBadge label="Approval required" tone="info" />
                  )}
                  {isRuntimeUnavailable && (
                    <StatusBadge label="Runtime unavailable" tone="warning" />
                  )}
                </div>
                <p className="mt-1 text-xs text-[var(--ls-muted)]">{tool.description}</p>
              </div>

              <div className="flex flex-wrap items-center gap-1">
                {MODES.map((m) => (
                  <button
                    key={m.value}
                    type="button"
                    onClick={() => handleModeChange(tool, m.value)}
                    aria-pressed={hasExplicitGrant && activeMode === m.value}
                    className={`rounded-[var(--ls-radius-control)] border px-2 py-1 text-xs font-medium transition-colors ${
                      hasExplicitGrant && activeMode === m.value
                        ? m.value === 'deny'
                          ? 'border-[var(--ls-state-danger-fg)] bg-[var(--ls-state-danger-fg)] text-white'
                          : 'border-[var(--ls-brand-800)] bg-[var(--ls-brand-800)] text-white'
                        : 'border-[var(--ls-border)] bg-[var(--ls-surface)] text-[var(--ls-ink-secondary)] hover:bg-[var(--ls-hover)]'
                    }`}
                  >
                    {m.label}
                  </button>
                ))}
                {hasExplicitGrant && (
                  <button
                    type="button"
                    onClick={() => handleClearGrant(tool.tool_name)}
                    className="rounded-[var(--ls-radius-control)] border border-[var(--ls-divider)] px-2 py-1 text-xs text-[var(--ls-muted)] hover:bg-[var(--ls-hover)] hover:text-[var(--ls-ink)]"
                    title="Clear explicit override and inherit server default deny"
                  >
                    Clear
                  </button>
                )}
              </div>
            </div>

            {isHighRiskUnapproved ? (
              <p className="mt-2 rounded border border-[var(--ls-state-warning-border)] bg-[var(--ls-state-warning-bg)] px-2.5 py-1.5 text-xs text-[var(--ls-state-warning-fg)]">
                Publish blocked: {tool.tool_name} is high-risk and must use Require Approval or Deny unless listed in human approval policy.
              </p>
            ) : null}

            {tool.supports_scope_patterns ? (
              <div className="mt-2.5">
                <label className="block text-[11px] font-medium text-[var(--ls-muted)]">
                  Scope patterns (comma-separated, optional)
                </label>
                <input
                  type="text"
                  value={(current?.scope_patterns ?? []).join(', ')}
                  onChange={(e) => handleScopeChange(tool, e.target.value)}
                  placeholder="e.g. dept:water, taluka:nagpur"
                  className="mt-1 w-full rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] bg-[var(--ls-surface)] px-2.5 py-1.5 font-mono text-xs text-[var(--ls-ink)]"
                />
              </div>
            ) : null}
          </div>
        )
      })}
    </div>
  )
}
