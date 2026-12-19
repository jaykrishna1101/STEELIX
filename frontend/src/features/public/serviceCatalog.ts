export interface ServiceDirectoryEntry {
  slug: string
  categoryName: string
  categoryMatchKeywords: string[]
  departmentName: string
  summary: string
  slaDays: number
  examples: string[]
}

export const SERVICE_CATALOG: ServiceDirectoryEntry[] = [
  {
    slug: 'water-supply',
    categoryName: 'Water supply',
    categoryMatchKeywords: ['water', 'pipeline', 'supply'],
    departmentName: 'Water Supply Department',
    summary: 'Supply interruptions, pipeline leaks, contamination, and low water pressure.',
    slaDays: 3,
    examples: ['No water supply in ward', 'Burst main pipe', 'Contaminated tap water'],
  },
  {
    slug: 'roads-transport',
    categoryName: 'Roads & transport',
    categoryMatchKeywords: ['road', 'pothole', 'transport', 'footpath'],
    departmentName: 'Public Works Department',
    summary: 'Potholes, damaged roads, broken footpaths, and public infrastructure hazards.',
    slaDays: 7,
    examples: ['Deep potholes on main road', 'Broken pedestrian footpath', 'Damaged speed breaker'],
  },
  {
    slug: 'sanitation',
    categoryName: 'Sanitation',
    categoryMatchKeywords: ['sanitation', 'waste', 'garbage', 'drain'],
    departmentName: 'Solid Waste & Sanitation',
    summary: 'Waste collection, blocked drains, overflowing bins, and street cleanliness.',
    slaDays: 2,
    examples: ['Missed waste collection', 'Blocked storm drain', 'Overflowing community bin'],
  },
  {
    slug: 'street-lighting',
    categoryName: 'Street lighting',
    categoryMatchKeywords: ['light', 'streetlight', 'electrical', 'pole'],
    departmentName: 'Electrical & Street Lighting',
    summary: 'Damaged or non-functional streetlights and exposed junction boxes.',
    slaDays: 3,
    examples: ['Dark street segment', 'Broken pole fixture', 'Timer malfunction'],
  },
  {
    slug: 'environment',
    categoryName: 'Environment',
    categoryMatchKeywords: ['environment', 'park', 'tree', 'pollution', 'burning'],
    departmentName: 'Environment & Parks',
    summary: 'Open waste burning, noise pollution, fallen trees, and public space upkeep.',
    slaDays: 5,
    examples: ['Illegal waste burning', 'Fallen tree hazard', 'Park upkeep issue'],
  },
  {
    slug: 'animal-husbandry',
    categoryName: 'Animal welfare',
    categoryMatchKeywords: ['animal', 'husbandry', 'stray', 'veterinary'],
    departmentName: 'Animal Husbandry Department',
    summary: 'Stray animal care, veterinary support, and animal-related civic concerns.',
    slaDays: 5,
    examples: ['Injured stray animal', 'Veterinary camp request'],
  },
]

export function resolveServiceSlugFromCatalog(
  rawSlug: string | null | undefined,
): ServiceDirectoryEntry | null {
  if (!rawSlug) return null
  const normalized = rawSlug.trim().toLowerCase()
  return SERVICE_CATALOG.find((item) => item.slug === normalized) ?? null
}
