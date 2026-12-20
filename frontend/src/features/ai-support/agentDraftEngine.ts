import { prepareCaseDraft } from '../ai-case/api'
import { reverseGeocodeCoordinates } from '../../services/loksunoApi'
import type { CategoryMasterItem, JurisdictionItem, LanguageCode } from '../../types/citizen'
import type { AgentGpsPayload } from './grievanceDraftBridge'
import type { PrefilledGrievanceDraft } from './supportTypes'

export interface ConversationSnippet {
  role: 'citizen' | 'assistant'
  content: string
  grievanceDraft?: PrefilledGrievanceDraft | null
  draftPromptKind?: string
}

export interface DetectedLocationResult {
  locationOn: boolean
  permissionState?: 'granted' | 'denied' | 'unavailable'
  gpsLocation?: AgentGpsPayload
  addressText?: string
  fullDisplayAddress?: string
}

const PLACEHOLDER_LOCALITIES = new Set([
  'current gps location',
  'gps location',
  'current location',
  'live location',
  'user location',
  'my location',
  'location',
  'unknown',
  'not provided',
  'not specified',
  'n/a',
  'na',
  'none',
  'null',
])

export function sanitizeLocalityText(raw: string | null | undefined): string {
  const clean = (raw ?? '').trim()
  if (!clean) return ''
  const normalized = clean.replace(/\s+/g, ' ').toLowerCase()
  return PLACEHOLDER_LOCALITIES.has(normalized) ? '' : clean
}

const META_CHAT_PATTERNS = [
  /^please draft a clear grievance/i,
  /^draft (the )?grievance/i,
  /^fill (the )?grievance/i,
  /^(yes|no|haan|nahi|ok|okay|done|skip|confirm|submit)\b/i,
]

const GENERIC_PLACEHOLDER_TITLES = new Set([
  'civic grievance draft',
  'grievance draft',
  'civic service request',
  'new grievance',
])

const CATEGORY_KEYWORD_GROUPS: Array<{
  keywords: string[]
  categoryHints: string[]
  subcategoryHints?: string[]
  preferredId?: string
}> = [
  {
    keywords: [
      'pole',
      'fallen pole',
      'electric pole',
      'wire',
      'cable',
      'exposed',
      'shock',
      'spark',
      'short circuit',
      'transformer',
      'live',
      'current',
      'power',
      'outage',
      'msedcl',
      'mahavitaran',
      'बिजली',
      'विद्युत',
      'पॉवर',
      'मीटर',
      'खंभा',
      'वीज',
      'खांब',
    ],
    categoryHints: ['street lighting and electricity', 'electricity', 'power', 'msedcl'],
    subcategoryHints: ['exposed wire', 'electrical hazard', 'pole'],
    preferredId: 'C010',
  },
  {
    keywords: ['streetlight', 'street light', 'lamp', 'bulb', 'dark', 'दिवा', 'outage', 'power cut', 'blackout'],
    categoryHints: ['street lighting and electricity', 'street lighting'],
    subcategoryHints: ['streetlight not working'],
    preferredId: 'C009',
  },
  {
    keywords: [
      'pipe',
      'pipeline',
      'leak',
      'leakage',
      'burst',
      'tap',
      'water',
      'tanker',
      'drinking',
      'supply',
      'पानी',
      'पाणी',
      'नल',
      'पाईप',
    ],
    categoryHints: ['water supply'],
    subcategoryHints: ['pipeline leakage', 'irregular water supply', 'water quality'],
    preferredId: 'C003',
  },
  {
    keywords: [
      'drain',
      'drainage',
      'sewage',
      'sewer',
      'gutter',
      'flood',
      'waterlogging',
      'blocked',
      'overflow',
      'नाली',
      'गटार',
    ],
    categoryHints: ['drainage and flooding', 'sanitation'],
    subcategoryHints: ['blocked drainage'],
    preferredId: 'C008',
  },
  {
    keywords: ['garbage', 'trash', 'waste', 'litter', 'dump', 'bin', 'dustbin', 'clean', 'कचरा', 'स्वच्छता'],
    categoryHints: ['sanitation and waste', 'sanitation'],
    subcategoryHints: ['missed waste collection', 'open dumping'],
    preferredId: 'C006',
  },
  {
    keywords: ['pothole', 'road', 'crater', 'highway', 'asphalt', 'footpath', 'sidewalk', 'सड़क', 'गड्ढा', 'रस्ता', 'खड्डा'],
    categoryHints: ['roads and infrastructure', 'roads'],
    subcategoryHints: ['potholes', 'damaged roads', 'footpath'],
    preferredId: 'C001',
  },
  {
    keywords: ['health', 'hospital', 'clinic', 'mosquito', 'dengue', 'malaria', 'medical'],
    categoryHints: ['public health services', 'health'],
    subcategoryHints: ['public health centre', 'unsafe public sanitation'],
    preferredId: 'C011',
  },
  {
    keywords: ['bus', 'transport', 'bus stop', 'auto', 'traffic'],
    categoryHints: ['transport'],
    preferredId: 'C021',
  },
  {
    keywords: [
      'threat',
      'bribe',
      'corrupt',
      'police',
      'crime',
      'unsafe',
      'violence',
      'disturbance',
      'nuisance',
      'shouting',
      'crowd',
      'fight',
      'quarrel',
      'noise',
      'रिश्वत',
      'लाच',
      'भ्रष्टाचार',
      'धमकी',
      'हंगामा',
      'गोंधळ',
      'भांडण',
      'पोलीस',
      'पुलिस',
    ],
    categoryHints: ['public safety'],
    subcategoryHints: ['threat', 'public safety'],
    preferredId: 'C026',
  },
]

const META_PREFIX_REGEX =
  /^(?:please\s+)?(?:draft|fill)(?:\s+(?:a|the))?\s+grievance(?:\s+(?:for\s+me|for\s+this\s+issue))?\s*[:,-]?\s*/i

const CONVERSATIONAL_GREETING_REGEX =
  /^(?:(?:hey|hi|hello|dear|namaste|namaskar)\s*(?:loksuno\s*)?(?:sahayak|सहायक|ai|assistant|bot|sir|madam)?\s*[,!.:-]?\s*)+(?:so\s+|well\s+|actually\s+|please\s+|plz\s+)?/i

export function cleanCitizenIssueStatement(raw: string): string {
  const trimmed = raw.trim()
  if (
    /^draft\s+a\s+formal\s+grievance\s+for\s+this\s+civic\s+issue:/i.test(trimmed) ||
    (/\*\*title:\*\*/i.test(trimmed) && /\*\*description:\*\*/i.test(trimmed))
  ) {
    return ''
  }
  const strippedMeta = trimmed.replace(META_PREFIX_REGEX, '').trim()
  const strippedGreeting = strippedMeta.replace(CONVERSATIONAL_GREETING_REGEX, '').trim()
  const chosen = strippedGreeting || strippedMeta
  if (!chosen) return ''
  return chosen.charAt(0).toUpperCase() + chosen.slice(1)
}

export function looksLikeCivicProblem(text: string): boolean {
  const clean = text.trim().toLowerCase()
  if (!clean || clean.length < 6) return false
  if (
    /^(?:how|what|where|when|who|can you explain|show me|find my|check my)/i.test(clean) &&
    !CATEGORY_KEYWORD_GROUPS.some((g) => g.keywords.some((kw) => clean.includes(kw)))
  ) {
    return false
  }
  if (CATEGORY_KEYWORD_GROUPS.some((g) => g.keywords.some((kw) => clean.includes(kw)))) {
    return true
  }
  return /\b(fallen|broken|damaged|blocked|overflowing|burst|not working|issue|problem|complaint|hazard|garbage|sewer|outage|no water|no power|dirty)\b/i.test(
    clean,
  )
}

export function looksLikeDraftOfferReply(replyText: string): boolean {
  return /(?:draft a grievance|draft.*title.*description|submission form|submit a (?:new )?grievance|raise a grievance|file a grievance)/i.test(
    replyText,
  )
}

export function extractCitizenIssueText(messages: ConversationSnippet[]): string {
  const pureGreetingRx =
    /^(hi|hello|hey|namaste|good\s+(?:morning|afternoon|evening)|ok|okay|thanks|thank\s+you)[!.\s]*$/i
  // Find the boundary of the last completed draft/photo prompt so earlier grievances don't bleed in
  let startIdx = 0
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const m = messages[i]
    if (
      m.role === 'assistant' &&
      (Boolean(m.grievanceDraft) ||
        m.draftPromptKind === 'photo_choice' ||
        m.draftPromptKind === 'upload_photo')
    ) {
      startIdx = i + 1
      break
    }
  }

  const extractFromSlice = (slice: ConversationSnippet[]) =>
    slice
      .filter((m) => m.role === 'citizen')
      .map((m) => cleanCitizenIssueStatement(m.content))
      .filter(
        (text) =>
          text.length >= 4 &&
          !pureGreetingRx.test(text) &&
          !META_CHAT_PATTERNS.some((rx) => rx.test(text)),
      )

  const recentLines = extractFromSlice(messages.slice(startIdx))
  if (recentLines.length > 0) {
    return recentLines.join('. ').trim()
  }

  // Fallback: if user clicked "Draft the grievance for me" right after a completed draft,
  // pick only the latest civic-problem citizen turn rather than joining the entire chat.
  const allLines = extractFromSlice(messages)
  for (let i = allLines.length - 1; i >= 0; i -= 1) {
    if (looksLikeCivicProblem(allLines[i])) {
      return allLines[i]
    }
  }
  return allLines.length > 0 ? allLines[allLines.length - 1] : ''
}

export function extractAiDraftFromMessages(messages: ConversationSnippet[]): {
  title?: string
  description?: string
  departmentHint?: string
} {
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const msg = messages[i]
    if (
      msg.role === 'assistant' &&
      (Boolean(msg.grievanceDraft) ||
        msg.draftPromptKind === 'photo_choice' ||
        msg.draftPromptKind === 'upload_photo')
    ) {
      // Do not reuse formatted drafts from before a completed draft boundary
      break
    }
    if (msg.role !== 'assistant') continue
    const titleMatch = /\*{0,2}Title:\*{0,2}\s*(.+)/i.exec(msg.content)
    const descMatch =
      /\*{0,2}Description:\*{0,2}\s*([\s\S]+?)(?=\n\s*\*{0,2}(?:Suggested Department|Department|Category|Would you like)|$)/i.exec(
        msg.content,
      )
    const deptMatch = /\*{0,2}(?:Suggested )?Department:\*{0,2}\s*(.+)/i.exec(msg.content)
    if (titleMatch?.[1] || descMatch?.[1]) {
      return {
        title: titleMatch?.[1]?.trim().replace(/^\*+|\*+$/g, ''),
        description: descMatch?.[1]?.trim().replace(/^\*+|\*+$/g, ''),
        departmentHint: deptMatch?.[1]?.trim().replace(/^\*+|\*+$/g, ''),
      }
    }
  }
  return {}
}

function buildSmartTitle(issueText: string): string {
  const cleaned = cleanCitizenIssueStatement(issueText).replace(/\s+/g, ' ')
  const lower = cleaned.toLowerCase()

  if (/(electric|power|msedcl).*pole|pole.*(fall|broken|damage|lean)|fallen.*pole/i.test(lower)) {
    return 'Dangerous fallen electric pole hazard blocking the street'
  }
  if (/(exposed|live|hanging|broken).*(wire|cable)|electric.*shock|spark/i.test(lower)) {
    return 'Exposed electrical wire and public safety hazard'
  }
  if (/streetlight|street\s*light|lamp.*not working/i.test(lower)) {
    return 'Non-functional street lights causing dark roadway hazard'
  }
  if (/pipe.*leak|leak.*pipe|burst.*pipe|water.*leak/i.test(lower)) {
    return 'Water pipeline leakage and supply wastage complaint'
  }
  if (/no water|water.*shortage|irregular.*water/i.test(lower)) {
    return 'Irregular or disrupted drinking water supply complaint'
  }
  if (/drain|sewage|gutter|overflow|waterlog/i.test(lower)) {
    return 'Blocked drainage and sewage overflow in residential area'
  }
  if (/pothole|damaged road|broken road|crater/i.test(lower)) {
    return 'Damaged road surface and severe pothole hazard'
  }
  if (/garbage|waste|litter|trash|dump/i.test(lower)) {
    return 'Uncollected garbage and solid waste accumulation complaint'
  }

  if (!cleaned) return 'Urgent civic infrastructure complaint'
  const firstClause = cleaned.split(/[.!?\n]/)[0]?.trim() || cleaned
  const sentence = firstClause.charAt(0).toUpperCase() + firstClause.slice(1)
  return sentence.length > 110 ? `${sentence.slice(0, 107).trim()}...` : sentence
}

function buildDetailedDescription(issueText: string, addressHint?: string): string {
  const cleaned = cleanCitizenIssueStatement(issueText).replace(/\s+/g, ' ').replace(/[.]+$/, '')
  const lower = cleaned.toLowerCase()
  const locationPhrase = addressHint?.trim() ? ` near ${addressHint.trim()}` : ''

  if (/(electric|power|msedcl).*pole|pole.*(fall|broken|damage|lean)|fallen.*pole/i.test(lower)) {
    return (
      `An electric pole has fallen down in our street${locationPhrase}, creating a severe public safety hazard ` +
      `for residents, pedestrians, and passing vehicles due to potential live electrical lines and road obstruction. ` +
      `Immediate site inspection, power isolation if required, and urgent removal/restoration of the damaged pole ` +
      `are requested to prevent accidents or prolonged power supply disruption.`
    )
  }
  if (/(exposed|live|hanging|broken).*(wire|cable)|electric.*shock|spark/i.test(lower)) {
    return (
      `Exposed or hanging electrical wiring has been observed${locationPhrase}, posing an immediate risk of electrocution ` +
      `or short-circuit fire to citizens and children in the vicinity. Urgent electrical safety intervention and repair ` +
      `by the Electricity Distribution Department are requested.`
    )
  }
  if (/streetlight|street\s*light|lamp/i.test(lower)) {
    return (
      `The street lighting${locationPhrase} is currently non-functional (${cleaned}), leaving the stretch in complete darkness ` +
      `after sunset and creating safety concerns for commuters and residents. Kindly inspect and restore the street light promptly.`
    )
  }
  if (/pipe.*leak|leak|burst.*pipe/i.test(lower)) {
    return (
      `A water supply pipeline leakage has been reported${locationPhrase} (${cleaned}), resulting in continuous water wastage, ` +
      `low supply pressure to households, and slippery/waterlogged road conditions. Immediate repair by the Water Supply Department is requested.`
    )
  }
  if (/drain|sewage|gutter|overflow|waterlog/i.test(lower)) {
    return (
      `Blocked drainage and sewage overflow have been reported${locationPhrase} (${cleaned}), causing foul odour, unhygienic ` +
      `conditions, and health risks for nearby residents. Urgent desilting and cleaning of the drain are requested.`
    )
  }
  if (/pothole|damaged road|broken road|crater/i.test(lower)) {
    return (
      `Severe road surface damage and potholes exist${locationPhrase} (${cleaned}), causing traffic congestion and risking ` +
      `vehicular damage and accidents for daily commuters. Urgent road repair work is requested.`
    )
  }
  if (/garbage|waste|litter|trash/i.test(lower)) {
    return (
      `Accumulation of uncollected garbage and solid waste has been observed${locationPhrase} (${cleaned}), creating ` +
      `unsanitary conditions and attracting stray animals and pests. Prompt waste clearance and regular collection are requested.`
    )
  }

  return (
    `Civic grievance reported${locationPhrase}: ${cleaned}. This issue is causing significant inconvenience and concern ` +
    `for local residents and requires timely inspection and resolution by the concerned municipal department.`
  )
}

export function formatReadableAddressFromReverse(
  displayAddress?: string | null,
  localityHint?: string | null,
): string {
  const cleanDisplay = displayAddress?.replace(/\s+/g, ' ').trim() ?? ''
  if (cleanDisplay) {
    const parts = cleanDisplay
      .split(',')
      .map((p) => p.trim())
      .filter((p) => {
        if (!p) return false
        if (/^india$/i.test(p)) return false
        if (/^maharashtra$/i.test(p)) return false
        if (/^\d{6}$/.test(p)) return false
        if (/^nagpur district$/i.test(p)) return false
        return true
      })

    const deduped: string[] = []
    for (const part of parts) {
      if (!deduped.some((existing) => existing.toLowerCase() === part.toLowerCase())) {
        deduped.push(part)
      }
      if (deduped.length >= 4) break
    }
    const joined = deduped.join(', ').trim()
    if (joined.length >= 2) {
      return joined.slice(0, 200)
    }
  }

  return (localityHint ?? cleanDisplay).replace(/\s+/g, ' ').trim().slice(0, 200)
}

export async function generateStructuredDraftText(params: {
  messages: ConversationSnippet[]
  issueOverride?: string
  addressHint?: string
  language: LanguageCode
  hasAuthToken: boolean
  aiDraftReplyText?: string | null
  langGraphDraft?: PrefilledGrievanceDraft | null
}): Promise<{
  title: string
  description: string
  categoryHint?: string
  departmentHint?: string
}> {
  const rawIssue = (params.issueOverride || extractCitizenIssueText(params.messages)).trim()
  const cleanedIssue = cleanCitizenIssueStatement(rawIssue)

  const combinedMessages: ConversationSnippet[] = params.aiDraftReplyText
    ? [...params.messages, { role: 'assistant', content: params.aiDraftReplyText }]
    : params.messages
  const fromChat = extractAiDraftFromMessages(combinedMessages)
  const lgDraft = params.langGraphDraft ?? null
  const lgTitle = lgDraft?.title?.trim() ?? ''
  const lgDesc = lgDraft?.description?.trim() ?? ''

  let title =
    lgTitle.length >= 5 && !GENERIC_PLACEHOLDER_TITLES.has(lgTitle.toLowerCase())
      ? lgTitle
      : fromChat.title &&
          fromChat.title.length >= 5 &&
          !GENERIC_PLACEHOLDER_TITLES.has(fromChat.title.toLowerCase())
        ? fromChat.title
        : buildSmartTitle(cleanedIssue)

  let description =
    lgDesc.length >= 40
      ? lgDesc
      : fromChat.description && fromChat.description.length >= 25
        ? fromChat.description
        : buildDetailedDescription(cleanedIssue, params.addressHint)

  let categoryHint: string | undefined =
    lgDraft?.subcategory?.trim() ||
    lgDraft?.category_name?.trim() ||
    lgDraft?.category_hint?.trim() ||
    undefined
  let departmentHint = lgDraft?.department_name?.trim() || fromChat.departmentHint

  // If LangGraph or AI reply draft already gave a detailed description & specific title, skip noisy override
  const hasGoodAiDraft = Boolean(
    (lgTitle.length >= 5 && !GENERIC_PLACEHOLDER_TITLES.has(lgTitle.toLowerCase()) && lgDesc.length >= 40) ||
      (fromChat.title &&
        !GENERIC_PLACEHOLDER_TITLES.has(fromChat.title.toLowerCase()) &&
        fromChat.description &&
        fromChat.description.length >= 40),
  )

  if (!hasGoodAiDraft && params.hasAuthToken && cleanedIssue.length >= 5) {
    try {
      const prepared = await prepareCaseDraft({
        language_code: params.language,
        citizen_message: cleanedIssue,
        location: params.addressHint
          ? { broad_locality: params.addressHint, citizen_confirmed: true }
          : undefined,
      })
      const prepTitle = prepared.title?.trim() ?? ''
      const prepDesc = prepared.description?.trim() ?? ''

      // Never replace a specific title with generic placeholders like "Civic grievance draft"
      if (
        prepTitle.length >= 5 &&
        !GENERIC_PLACEHOLDER_TITLES.has(prepTitle.toLowerCase()) &&
        buildSmartTitle(cleanedIssue) === cleanedIssue
      ) {
        title = prepTitle
      }
      // Only adopt prepared description if it is meaningfully detailed (not merely echoing short citizen text)
      if (
        prepDesc.length > cleanedIssue.length + 25 &&
        prepDesc.length >= 40
      ) {
        description = prepDesc
      }
      categoryHint = prepared.suggested_subcategory || prepared.suggested_category_id || undefined
      departmentHint = departmentHint || prepared.suggested_department_code || undefined
    } catch {
      // Keep smart detailed synthesis
    }
  }

  return {
    title: title.slice(0, 200),
    description: description.slice(0, 5000),
    categoryHint,
    departmentHint,
  }
}

export function matchCategoryFromCatalog(
  issueText: string,
  categories: CategoryMasterItem[],
  hints?: { categoryHint?: string; departmentHint?: string },
): CategoryMasterItem | null {
  if (categories.length === 0) return null

  const combined = [cleanCitizenIssueStatement(issueText), hints?.categoryHint, hints?.departmentHint]
    .filter(Boolean)
    .join(' ')
    .toLowerCase()

  const activeCategoryHints = new Set<string>()
  const activeSubcategoryHints = new Set<string>()
  const preferredIds = new Set<string>()

  for (const group of CATEGORY_KEYWORD_GROUPS) {
    if (group.keywords.some((kw) => combined.includes(kw))) {
      for (const h of group.categoryHints) activeCategoryHints.add(h)
      for (const s of group.subcategoryHints ?? []) activeSubcategoryHints.add(s)
      if (group.preferredId) preferredIds.add(group.preferredId)
    }
  }

  const genericLocationTokens = new Set([
    'street',
    'home',
    'near',
    'main',
    'lane',
    'nagar',
    'colony',
    'ward',
    'area',
    'chowk',
    'gate',
  ])
  const tokens = combined
    .split(/[^\p{L}\p{N}]+/u)
    .map((tok) => tok.trim())
    .filter((tok) => tok.length >= 3 && !genericLocationTokens.has(tok))

  let bestItem: CategoryMasterItem | null = null
  let bestScore = -1

  for (const cat of categories) {
    const catLower = cat.category_name.toLowerCase()
    const subLower = cat.subcategory.toLowerCase()
    const deptLower = cat.responsible_department_name.toLowerCase()
    const haystack = `${catLower} ${subLower} ${deptLower} ${cat.responsible_department_code.toLowerCase()}`
    let score = 0

    if (preferredIds.has(cat.category_id)) score += 12
    for (const s of activeSubcategoryHints) {
      if (subLower.includes(s)) score += 10
    }
    for (const h of activeCategoryHints) {
      if (haystack.includes(h)) score += 6
    }
    for (const tok of tokens) {
      if (subLower.includes(tok)) score += 5
      else if (catLower.includes(tok)) score += 4
      else if (deptLower.includes(tok)) score += 3
    }

    if (score > bestScore) {
      bestScore = score
      bestItem = cat
    }
  }

  if (bestScore > 0 && bestItem) {
    return bestItem
  }

  return (
    categories.find((c) => /general|other|civic/i.test(c.category_name)) ??
    categories[0] ??
    null
  )
}

export function matchJurisdictionFromText(
  text: string | null | undefined,
  jurisdictions: JurisdictionItem[],
): JurisdictionItem | null {
  if (!text || jurisdictions.length === 0) return null
  const lower = text.toLowerCase()
  for (const j of jurisdictions) {
    const cleanName = j.name.trim().toLowerCase()
    if (cleanName && lower.includes(cleanName)) {
      return j
    }
    const codeSuffix = j.jurisdiction_code.split(/[-_]/).pop()?.trim().toLowerCase()
    if (codeSuffix && codeSuffix.length >= 3 && lower.includes(codeSuffix)) {
      return j
    }
  }
  return null
}

export async function tryAutoDetectCurrentAddress(
  language: LanguageCode,
  canCallReverseApi: boolean,
): Promise<DetectedLocationResult> {
  if (typeof navigator === 'undefined' || !('geolocation' in navigator)) {
    return { locationOn: false, permissionState: 'unavailable' }
  }

  if ('permissions' in navigator && typeof navigator.permissions?.query === 'function') {
    try {
      const perm = await navigator.permissions.query({ name: 'geolocation' })
      if (perm.state === 'denied') {
        return { locationOn: false, permissionState: 'denied' }
      }
    } catch {
      // Continue with getCurrentPosition if permissions.query is unsupported
    }
  }

  let errorCode: number | null = null
  const pos = await new Promise<GeolocationPosition | null>((resolve) => {
    try {
      navigator.geolocation.getCurrentPosition(
        (position) => resolve(position),
        (err) => {
          errorCode = err?.code ?? null
          resolve(null)
        },
        { enableHighAccuracy: true, timeout: 10000, maximumAge: 30000 },
      )
    } catch {
      resolve(null)
    }
  })

  if (!pos) {
    return {
      locationOn: false,
      permissionState: errorCode === 1 ? 'denied' : 'unavailable',
    }
  }

  const latitude = Math.round(pos.coords.latitude * 1_000_000) / 1_000_000
  const longitude = Math.round(pos.coords.longitude * 1_000_000) / 1_000_000
  const accuracyMetres =
    typeof pos.coords.accuracy === 'number' && Number.isFinite(pos.coords.accuracy)
      ? Math.round(pos.coords.accuracy * 100) / 100
      : null
  const capturedAt = new Date(pos.timestamp || Date.now()).toISOString()

  let addressText: string | undefined
  let fullDisplayAddress: string | undefined

  if (canCallReverseApi) {
    try {
      const rev = await reverseGeocodeCoordinates({ latitude, longitude, language })
      if (rev.found && rev.result) {
        fullDisplayAddress = rev.result.display_address
        addressText = formatReadableAddressFromReverse(
          rev.result.display_address,
          rev.result.locality_hint,
        )
      }
    } catch {
      // Fall through to Nominatim direct lookup
    }
  }

  if (!addressText && typeof fetch === 'function') {
    try {
      const url = `https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat=${latitude.toFixed(
        6,
      )}&lon=${longitude.toFixed(6)}&accept-language=${encodeURIComponent(language)}`
      const res = await fetch(url, { headers: { Accept: 'application/json' } })
      if (res.ok) {
        const data = (await res.json()) as {
          display_name?: string
          address?: {
            road?: string
            suburb?: string
            neighbourhood?: string
            village?: string
            town?: string
            city?: string
          }
        }
        fullDisplayAddress = data.display_name || undefined
        const structuredParts = [
          data.address?.road,
          data.address?.neighbourhood || data.address?.suburb,
          data.address?.village || data.address?.town || data.address?.city,
        ].filter((p): p is string => Boolean(p && p.trim()))
        addressText = formatReadableAddressFromReverse(
          data.display_name,
          structuredParts.join(', '),
        )
      }
    } catch {
      // Ignore fallback network failure
    }
  }

  return {
    locationOn: true,
    permissionState: 'granted',
    gpsLocation: {
      latitude,
      longitude,
      accuracyMetres,
      capturedAt,
      displayAddress: fullDisplayAddress ?? addressText ?? null,
    },
    addressText,
    fullDisplayAddress,
  }
}
