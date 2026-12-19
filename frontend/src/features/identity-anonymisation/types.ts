export type DisclosureAudience =
  | 'PUBLIC'
  | 'OFFICER_EXTERNAL'
  | 'OPEN_DATA'
  | 'TRANSPARENCY_REPORT'

export interface AnonymisedGrievanceProjection {
  id: string
  tracking_ref: string
  title: string
  canonical_status: string
  priority: string
  category_name: string
  broad_locality: string
  broad_taluka: string
  pseudonym_reporter: string
  masked_contact?: string | null
  exact_coordinates_withheld: boolean
  is_sensitive: boolean
  redacted_fields: string[]
  created_at: string
  updated_at: string
}

export interface BatchSafeExportRequest {
  grievance_ids: string[]
  audience?: DisclosureAudience
}

export interface BatchSafeExportResponse {
  items: AnonymisedGrievanceProjection[]
  total_processed: number
  audience: DisclosureAudience
  audit_storage_mode: 'persisted' | 'migration_pending'
}
