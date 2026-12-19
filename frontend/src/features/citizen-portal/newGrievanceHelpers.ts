import type { StagedEvidenceItem } from '../../components/EvidenceAttachmentSection'
import type { TranslationKey, TranslationVars } from '../../i18n/i18n'
import {
  MAX_EVIDENCE_FILES_PER_GRIEVANCE,
  validateClientEvidenceFile,
} from '../evidence/evidence-utils'

export type ValidationField =
  | 'title'
  | 'category'
  | 'subcategory'
  | 'description'
  | 'taluka'
  | 'locality'
  | 'incidentDate'
  | 'locationPin'
  | 'confirm'
  | null

export function getTodayIstDateString(): string {
  try {
    return new Intl.DateTimeFormat('en-CA', {
      timeZone: 'Asia/Kolkata',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).format(new Date())
  } catch {
    return new Date().toISOString().slice(0, 10)
  }
}

export function stageAcceptedEvidenceFiles(
  files: File[],
  existingCount: number,
  t: (key: TranslationKey, vars?: TranslationVars) => string,
): { accepted: StagedEvidenceItem[]; error: string | null } {
  const remaining = Math.max(0, MAX_EVIDENCE_FILES_PER_GRIEVANCE - existingCount)
  if (remaining <= 0) {
    return {
      accepted: [],
      error: t('evidence.errors.maxFilesExceeded', { maxFiles: MAX_EVIDENCE_FILES_PER_GRIEVANCE }),
    }
  }
  const accepted: StagedEvidenceItem[] = []
  let error: string | null = null
  for (const file of files) {
    if (accepted.length >= remaining) {
      error = t('evidence.errors.maxFilesExceeded', { maxFiles: MAX_EVIDENCE_FILES_PER_GRIEVANCE })
      break
    }
    const errCode = validateClientEvidenceFile(file)
    if (errCode) {
      error = t(`evidence.errors.${errCode}` as TranslationKey, { name: file.name, maxSizeMb: 10 })
      continue
    }
    accepted.push({
      localId: `${file.name}-${file.size}-${Date.now()}-${Math.random()}`,
      file,
      status: 'queued',
      progress: 0,
    })
  }
  return { accepted, error }
}
