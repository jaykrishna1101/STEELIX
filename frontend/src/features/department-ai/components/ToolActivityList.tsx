/**
 * Tool execution list for a department AI run or assistant message.
 * Adapted from OpenMausBot / Ylar (`src/components/ToolActivity.tsx`, Apache-2.0 License).
 */

import { useState } from 'react'
import type { ToolExecutionSummaryItem } from '../types'

interface ToolActivityListProps {
  items: ToolExecutionSummaryItem[]
}

export function ToolActivityList({ items }: ToolActivityListProps) {
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({})

  if (items.length === 0) {
    return null
  }

  const toggleItem = (callId: string) => {
    setExpandedIds((prev) => ({ ...prev, [callId]: !prev[callId] }))
  }

  return (
    <div className="space-y-2" data-testid="tool-activity-list">
      {items.map((item) => {
        const isExpanded = Boolean(expandedIds[item.call_id])
        return (
          <div
            key={item.call_id}
            className="rounded border border-[var(--ls-border)] bg-[#f8fafc] p-2.5 text-xs"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="font-mono font-semibold text-[#14213d]">{item.tool_name}</span>
                <span
                  className={`rounded border px-1.5 py-0.5 text-[11px] font-medium ${
                    item.allowed
                      ? 'border-emerald-300 bg-emerald-50 text-emerald-800'
                      : 'border-rose-300 bg-rose-50 text-[#8b1e24]'
                  }`}
                >
                  {item.allowed ? 'Completed' : `Blocked (${item.policy_outcome})`}
                </span>
              </div>
              <button
                type="button"
                onClick={() => toggleItem(item.call_id)}
                className="text-[11px] font-medium text-[#14213d] underline-offset-2 hover:underline"
              >
                {isExpanded ? 'Hide payload' : 'Inspect payload'}
              </button>
            </div>
            <p className="mt-1 text-[12px] text-[var(--ls-ink)]">{item.summary}</p>
            {isExpanded ? (
              <div className="mt-2 space-y-1.5 border-t border-[var(--ls-border)] pt-2 font-mono text-[11px] text-[var(--ls-muted)]">
                <div>
                  <span className="font-semibold text-[var(--ls-ink)]">Arguments: </span>
                  {JSON.stringify(item.arguments_preview)}
                </div>
                <div>
                  <span className="font-semibold text-[var(--ls-ink)]">Result: </span>
                  {JSON.stringify(item.output_preview)}
                </div>
              </div>
            ) : null}
          </div>
        )
      })}
    </div>
  )
}
