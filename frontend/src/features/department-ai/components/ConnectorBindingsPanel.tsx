/*
 * Adapted from OpenMausBot / Ylar (src/components/McpServersPanel.tsx & McpServerEditor.tsx)
 * Copyright 2026 Milind Soni and OpenMausBot contributors — Apache License 2.0.
 */

import { useState } from 'react'
import type { ConnectorBindingInput, ConnectorBindingRecord, ConnectorType } from '../types'

interface ConnectorBindingsPanelProps {
  bindings: ConnectorBindingInput[]
  persistedBindings?: ConnectorBindingRecord[]
  onChange: (next: ConnectorBindingInput[]) => void
}

const CONNECTOR_TYPES: Array<{ value: ConnectorType; label: string }> = [
  { value: 'mcp', label: 'MCP Server' },
  { value: 'knowledge_base', label: 'Department Knowledge Base' },
  { value: 'gmail', label: 'Gmail Connector (Phase 5 Ref)' },
  { value: 'database', label: 'Scoped DB Read View' },
  { value: 'webhook', label: 'Outbound Webhook' },
]

export function ConnectorBindingsPanel({
  bindings,
  persistedBindings = [],
  onChange,
}: ConnectorBindingsPanelProps) {
  const [newKey, setNewKey] = useState('')
  const [newType, setNewType] = useState<ConnectorType>('mcp')
  const [newName, setNewName] = useState('')
  const [newEndpoint, setNewEndpoint] = useState('')
  const [newSecretRef, setNewSecretRef] = useState('')
  const [newScopes, setNewScopes] = useState('')

  const persistedMap = new Map(persistedBindings.map((b) => [b.connector_key, b]))

  const handleAdd = () => {
    const cleanKey = newKey.trim().toLowerCase()
    const cleanName = newName.trim()
    if (!cleanKey || !cleanName) return
    const next: ConnectorBindingInput = {
      connector_key: cleanKey,
      connector_type: newType,
      display_name: cleanName,
      endpoint_ref: newEndpoint.trim(),
      secret_ref: newSecretRef.trim() ? newSecretRef.trim() : null,
      scopes: newScopes
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean),
      is_enabled: true,
    }
    onChange([...bindings.filter((b) => b.connector_key !== cleanKey), next])
    setNewKey('')
    setNewName('')
    setNewEndpoint('')
    setNewSecretRef('')
    setNewScopes('')
  }

  const handleToggleEnabled = (key: string) => {
    onChange(
      bindings.map((b) =>
        b.connector_key === key ? { ...b, is_enabled: !b.is_enabled } : b,
      ),
    )
  }

  const handleRemove = (key: string) => {
    onChange(bindings.filter((b) => b.connector_key !== key))
  }

  return (
    <div className="space-y-4">
      <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
        <strong>Secret Reference Policy:</strong> Only store secret references (e.g.{' '}
        <code className="font-mono">secret-ref:dept-water-mcp</code>,{' '}
        <code className="font-mono">vault:kv/dept/gmail</code>, or{' '}
        <code className="font-mono">env:DEPT_KB_TOKEN</code>). Raw API keys and OAuth tokens are rejected by the server. Saved connectors remain{' '}
        <strong>unverified</strong> until a backend health check verifies them.
      </div>

      {bindings.length > 0 ? (
        <div className="space-y-2">
          {bindings.map((binding) => {
            const persisted = persistedMap.get(binding.connector_key)
            const verificationStatus = persisted?.verification_status ?? 'unverified'

            return (
              <div
                key={binding.connector_key}
                className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface)] p-3"
              >
                <div className="space-y-1 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold text-[var(--ls-ink)]">
                      {binding.display_name}
                    </span>
                    <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-700">
                      {binding.connector_key}
                    </code>
                    <span className="rounded border border-[var(--ls-border)] px-1.5 py-0.5 text-[11px] uppercase text-[var(--ls-muted)]">
                      {binding.connector_type}
                    </span>
                    <span
                      className={`rounded border px-1.5 py-0.5 text-[11px] font-medium ${
                        verificationStatus === 'verified'
                          ? 'border-emerald-300 bg-emerald-50 text-emerald-800'
                          : verificationStatus === 'failed'
                            ? 'border-rose-300 bg-rose-50 text-rose-800'
                            : 'border-amber-300 bg-amber-50 text-amber-800'
                      }`}
                    >
                      {verificationStatus === 'verified'
                        ? 'Backend Verified'
                        : verificationStatus === 'failed'
                          ? 'Verification Failed'
                          : 'Configured (Unverified)'}
                    </span>
                  </div>
                  {binding.endpoint_ref ? (
                    <div className="text-[var(--ls-muted)]">
                      Endpoint Ref: <code className="font-mono">{binding.endpoint_ref}</code>
                    </div>
                  ) : null}
                  {binding.secret_ref ? (
                    <div className="text-[var(--ls-muted)]">
                      Secret Ref: <code className="font-mono">{binding.secret_ref}</code>
                    </div>
                  ) : null}
                  {binding.scopes.length > 0 ? (
                    <div className="text-[var(--ls-muted)]">Scopes: {binding.scopes.join(', ')}</div>
                  ) : null}
                  <div className="text-[11px] text-[var(--ls-muted)]">
                    Health: {persisted?.last_health_detail ?? 'Not yet verified by backend health check.'}
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => handleToggleEnabled(binding.connector_key)}
                    className={`rounded border px-2.5 py-1 text-xs font-medium ${
                      binding.is_enabled
                        ? 'border-[#14213d] bg-[#14213d] text-white'
                        : 'border-[var(--ls-border)] bg-white text-[var(--ls-muted)]'
                    }`}
                  >
                    {binding.is_enabled ? 'Enabled' : 'Disabled'}
                  </button>
                  <button
                    type="button"
                    onClick={() => handleRemove(binding.connector_key)}
                    className="rounded border border-rose-200 bg-white px-2.5 py-1 text-xs text-rose-700 hover:bg-rose-50"
                  >
                    Remove
                  </button>
                </div>
              </div>
            )
          })}
        </div>
      ) : (
        <p className="text-xs text-[var(--ls-muted)]">No connector bindings added for this department yet.</p>
      )}

      <div className="rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-3">
        <h4 className="text-xs font-semibold uppercase tracking-wide text-[var(--ls-ink)]">
          Add Connector Binding
        </h4>
        <div className="mt-2.5 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          <div>
            <label htmlFor="conn-key" className="block text-xs font-medium text-[var(--ls-muted)]">
              Connector Key
            </label>
            <input
              id="conn-key"
              type="text"
              value={newKey}
              onChange={(e) => setNewKey(e.target.value)}
              placeholder="e.g. water-gis-mcp"
              className="mt-1 w-full rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 font-mono text-xs"
            />
          </div>
          <div>
            <label htmlFor="conn-type" className="block text-xs font-medium text-[var(--ls-muted)]">
              Connector Type
            </label>
            <select
              id="conn-type"
              value={newType}
              onChange={(e) => setNewType(e.target.value as ConnectorType)}
              className="mt-1 w-full rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs"
            >
              {CONNECTOR_TYPES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="conn-name" className="block text-xs font-medium text-[var(--ls-muted)]">
              Display Name
            </label>
            <input
              id="conn-name"
              type="text"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="e.g. Municipal Water GIS Index"
              className="mt-1 w-full rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs"
            />
          </div>
          <div>
            <label htmlFor="conn-endpoint" className="block text-xs font-medium text-[var(--ls-muted)]">
              Endpoint Reference
            </label>
            <input
              id="conn-endpoint"
              type="text"
              value={newEndpoint}
              onChange={(e) => setNewEndpoint(e.target.value)}
              placeholder="e.g. mcp://water-gis.internal"
              className="mt-1 w-full rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 font-mono text-xs"
            />
          </div>
          <div>
            <label htmlFor="conn-secret-ref" className="block text-xs font-medium text-[var(--ls-muted)]">
              Secret Reference (Optional)
            </label>
            <input
              id="conn-secret-ref"
              type="text"
              value={newSecretRef}
              onChange={(e) => setNewSecretRef(e.target.value)}
              placeholder="secret-ref:water-gis-token"
              className="mt-1 w-full rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 font-mono text-xs"
            />
          </div>
          <div>
            <label htmlFor="conn-scopes" className="block text-xs font-medium text-[var(--ls-muted)]">
              Scopes (comma-separated)
            </label>
            <input
              id="conn-scopes"
              type="text"
              value={newScopes}
              onChange={(e) => setNewScopes(e.target.value)}
              placeholder="pipelines.read, valves.status"
              className="mt-1 w-full rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 font-mono text-xs"
            />
          </div>
        </div>
        <div className="mt-3">
          <button
            type="button"
            onClick={handleAdd}
            className="rounded border border-[#14213d] bg-[#14213d] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#1e2f56]"
          >
            Add Connector Reference
          </button>
        </div>
      </div>
    </div>
  )
}
