/*
 * Adapted from OpenMausBot / Ylar (src/components/bot-settings/PromptPreview.tsx)
 * Copyright 2026 Milind Soni and OpenMausBot contributors — Apache License 2.0.
 */

import type { DraftValidationPreviewResponse } from '../types'

interface PromptPreviewProps {
  preview: DraftValidationPreviewResponse | null
  isValidating: boolean
}

export function PromptPreview({ preview, isValidating }: PromptPreviewProps) {
  return (
    <section
      aria-label="Effective prompt and policy preview"
      className="rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface)] p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ls-border)] pb-3">
        <div>
          <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
            Effective Configuration & Prompt Preview
          </h3>
          <p className="text-xs text-[var(--ls-muted)]">
            Server-compiled effective instructions, active tool permissions, and policy locks.
          </p>
        </div>
        {preview ? (
          <span
            className={`rounded border px-2 py-0.5 text-xs font-medium ${
              preview.valid
                ? 'border-emerald-300 bg-emerald-50 text-emerald-800'
                : 'border-rose-300 bg-rose-50 text-rose-800'
            }`}
          >
            {preview.valid ? 'Validation Passed' : `${preview.errors.length} Validation Error(s)`}
          </span>
        ) : null}
      </div>

      {isValidating ? (
        <p className="mt-3 text-xs text-[var(--ls-muted)]">Running server-side validation preview…</p>
      ) : null}

      {preview ? (
        <div className="mt-3 space-y-3">
          <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
            <div className="rounded border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-2">
              <div className="text-[var(--ls-muted)]">Allowed Tools</div>
              <div className="mt-0.5 font-semibold text-[var(--ls-ink)]">
                {preview.effective_permissions.allowed_tools.length}
              </div>
            </div>
            <div className="rounded border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-2">
              <div className="text-[var(--ls-muted)]">Approval Gated</div>
              <div className="mt-0.5 font-semibold text-[var(--ls-ink)]">
                {preview.effective_permissions.approval_required_tools.length}
              </div>
            </div>
            <div className="rounded border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-2">
              <div className="text-[var(--ls-muted)]">Denied Tools</div>
              <div className="mt-0.5 font-semibold text-[var(--ls-ink)]">
                {preview.effective_permissions.denied_tools.length}
              </div>
            </div>
            <div className="rounded border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-2">
              <div className="text-[var(--ls-muted)]">Verified Connectors</div>
              <div className="mt-0.5 font-semibold text-[var(--ls-ink)]">
                {preview.effective_permissions.verified_connectors} /{' '}
                {preview.effective_permissions.configured_connectors}
              </div>
            </div>
          </div>

          <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded border border-[var(--ls-border)] bg-[#f8fafc] p-3 font-mono text-xs leading-relaxed text-[#0f172a]">
            {preview.effective_prompt_preview}
          </pre>

          <p className="font-mono text-[11px] text-[var(--ls-muted)]">
            Draft Content SHA-256: {preview.content_sha256}
          </p>
        </div>
      ) : (
        <p className="mt-3 text-xs text-[var(--ls-muted)]">
          Click <strong>Validate &amp; Preview</strong> to evaluate the current draft against server rules and inspect the effective configuration.
        </p>
      )}
    </section>
  )
}
