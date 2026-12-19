/*
 * Adapted from OpenMausBot / Ylar (src/components/bot-settings/sections.ts)
 * Copyright 2026 Milind Soni and OpenMausBot contributors — Apache License 2.0.
 */

export type DepartmentSectionKey =
  | 'overview'
  | 'members'
  | 'employee'
  | 'knowledge'
  | 'integrations'
  | 'settings'

export type DepartmentAiSectionId =
  | 'identity'
  | 'instructions'
  | 'capabilities'
  | 'scope'
  | 'limits'
  | 'versions'
  // Legacy section aliases preserved cleanly for compatibility
  | 'model'
  | 'tools'
  | 'safety'
  | 'preview'
  | 'revisions'
  | 'connectors'
  | 'knowledge'
  | 'operations'
  | 'departments'

export interface DepartmentAiSectionMeta {
  id: DepartmentAiSectionId
  label: string
  description: string
  keywords: string[]
}

/**
 * Approved 6 progressive-disclosure sections for AI employee configuration
 * (`/admin/departments/:departmentKey/employee?section=...`).
 */
export const AI_EMPLOYEE_STUDIO_SECTIONS: readonly DepartmentAiSectionMeta[] = [
  {
    id: 'identity',
    label: 'Identity & purpose',
    description: 'Employee display name, lifecycle status, purpose, and optional reusable template.',
    keywords: ['name', 'purpose', 'template', 'status', 'identity'],
  },
  {
    id: 'instructions',
    label: 'Instructions',
    description: 'Department triage conventions and optional compiled prompt preview.',
    keywords: ['prompt', 'instructions', 'guidance', 'rules'],
  },
  {
    id: 'capabilities',
    label: 'Capabilities & tools',
    description: 'Allowlisted capabilities, per-tool Allow / Require Approval / Deny / Clear grants, and scope patterns.',
    keywords: ['tools', 'grants', 'permissions', 'capabilities', 'approval'],
  },
  {
    id: 'scope',
    label: 'Scope & safety',
    description: 'Department/jurisdiction boundaries, escalation policy, and immutable platform policy locks.',
    keywords: ['jurisdiction', 'scope', 'ward', 'taluka', 'safety', 'escalation', 'sensitive', 'policy'],
  },
  {
    id: 'limits',
    label: 'Model & limits',
    description: 'Model provider, model identifier, temperature, step/tool/token budgets, and timeout.',
    keywords: ['model', 'provider', 'gemini', 'openai', 'limits', 'tokens', 'steps', 'timeout'],
  },
  {
    id: 'versions',
    label: 'Preview & Publish',
    description: 'Validate draft, inspect before/after diff, publish immutable revisions, and roll back history.',
    keywords: ['preview', 'validate', 'publish', 'diff', 'revision', 'history', 'rollback', 'sha256'],
  },
]

export const DEPARTMENT_AI_SECTIONS = AI_EMPLOYEE_STUDIO_SECTIONS

export function normalizeDepartmentSection(raw?: string | null): DepartmentSectionKey {
  const key = (raw ?? '').trim().toLowerCase()
  switch (key) {
    case 'members':
      return 'members'
    case 'employee':
    case 'ai':
    case 'studio':
      return 'employee'
    case 'knowledge':
    case 'rag':
      return 'knowledge'
    case 'integrations':
    case 'connectors':
    case 'mail':
    case 'gmail':
      return 'integrations'
    case 'settings':
    case 'splits':
      return 'settings'
    case 'overview':
    default:
      return 'overview'
  }
}

export function normalizeEmployeeStudioSection(raw?: string | null): DepartmentAiSectionId {
  const key = (raw ?? '').trim().toLowerCase()
  switch (key) {
    case 'instructions':
      return 'instructions'
    case 'capabilities':
    case 'tools':
      return 'capabilities'
    case 'scope':
    case 'safety':
      return 'scope'
    case 'limits':
    case 'model':
      return 'limits'
    case 'versions':
    case 'preview':
    case 'revisions':
      return 'versions'
    case 'identity':
    default:
      return 'identity'
  }
}

export function filterSectionsByQuery(query: string): DepartmentAiSectionMeta[] {
  const clean = query.trim().toLowerCase()
  if (!clean) return [...AI_EMPLOYEE_STUDIO_SECTIONS]
  return AI_EMPLOYEE_STUDIO_SECTIONS.filter(
    (s) =>
      s.label.toLowerCase().includes(clean) ||
      s.description.toLowerCase().includes(clean) ||
      s.keywords.some((kw) => kw.includes(clean)),
  )
}
