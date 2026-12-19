import type {
  CategoryMasterItem,
  JurisdictionItem,
  LanguageCode,
} from '../types/citizen'

/**
 * Controlled Multilingual Governance Catalog (GIGW 3.0 Aligned)
 * ---------------------------------------------------------------------------
 * Authoritative master entities (Categories, Subcategories, Departments,
 * Taluka Jurisdictions) come from LokSuno's Supabase PostgreSQL tables seeded
 * from official HackFusion CSV datasets.
 *
 * Per GIGW 3.0 & LS-201 governance rules:
 * 1. Never overwrite, mutate, or machine-translate authoritative database values.
 * 2. Only officially reviewed and approved Hindi (`hi`) and Marathi (`mr`)
 *    translations may be registered here, keyed by stable source IDs
 *    (`category_id`, `responsible_department_code`, `jurisdiction_code`).
 * 3. When an approved translation is absent for the active language, resolvers
 *    strictly preserve the authoritative source value verbatim.
 */
export type ControlledTranslationMap = Readonly<
  Record<string, Readonly<Partial<Record<LanguageCode, string>>>>
>

/** Approved official category_name translations keyed by `category_id` (e.g. "C003"). */
export const APPROVED_CATEGORY_LABELS: ControlledTranslationMap = {}

/** Approved official subcategory translations keyed by `category_id` (e.g. "C003"). */
export const APPROVED_SUBCATEGORY_LABELS: ControlledTranslationMap = {}

/** Approved official department translations keyed by `responsible_department_code` (e.g. "D002"). */
export const APPROVED_DEPARTMENT_LABELS: ControlledTranslationMap = {}

/** Approved official jurisdiction translations keyed by `jurisdiction_code` (e.g. "TALUKA-NANDED"). */
export const APPROVED_JURISDICTION_LABELS: ControlledTranslationMap = {}

function lookupControlledLabel(
  registry: ControlledTranslationMap,
  stableId: string | null | undefined,
  lang: LanguageCode,
  authoritativeFallback: string,
): string {
  if (!stableId || lang === 'en') {
    return authoritativeFallback
  }
  const approved = registry[stableId]?.[lang]
  return typeof approved === 'string' && approved.trim().length > 0
    ? approved
    : authoritativeFallback
}

export function resolveCategoryLabel(
  categoryId: string | null | undefined,
  authoritativeName: string,
  lang: LanguageCode,
  registry: ControlledTranslationMap = APPROVED_CATEGORY_LABELS,
): string {
  return lookupControlledLabel(registry, categoryId, lang, authoritativeName)
}

export function resolveSubcategoryLabel(
  categoryId: string | null | undefined,
  authoritativeSubcategory: string,
  lang: LanguageCode,
  registry: ControlledTranslationMap = APPROVED_SUBCATEGORY_LABELS,
): string {
  return lookupControlledLabel(registry, categoryId, lang, authoritativeSubcategory)
}

export function resolveDepartmentLabel(
  departmentCode: string | null | undefined,
  authoritativeDepartmentName: string,
  lang: LanguageCode,
  registry: ControlledTranslationMap = APPROVED_DEPARTMENT_LABELS,
): string {
  return lookupControlledLabel(registry, departmentCode, lang, authoritativeDepartmentName)
}

export function resolveJurisdictionLabel(
  jurisdiction: Pick<JurisdictionItem, 'jurisdiction_code' | 'name'>,
  lang: LanguageCode,
  registry: ControlledTranslationMap = APPROVED_JURISDICTION_LABELS,
): string {
  return lookupControlledLabel(
    registry,
    jurisdiction.jurisdiction_code,
    lang,
    jurisdiction.name,
  )
}

export function formatCategoryDisplay(
  item: Pick<CategoryMasterItem, 'category_id' | 'category_name' | 'subcategory'>,
  lang: LanguageCode,
): { categoryName: string; subcategoryName: string } {
  return {
    categoryName: resolveCategoryLabel(item.category_id, item.category_name, lang),
    subcategoryName: resolveSubcategoryLabel(item.category_id, item.subcategory, lang),
  }
}
