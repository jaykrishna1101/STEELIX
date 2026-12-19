import type { PageContext, SupportedLocale } from './supportTypes'

export interface ContextualQuickAction {
  id: string
  label: string
  prompt: string
  tourId?: string
}

export interface PageSupportMetadata {
  context: PageContext
  quickActions: ContextualQuickAction[]
  guideTargets: string[]
}

const LABELS: Record<SupportedLocale, Record<string, string>> = {
  en: {
    explainStatus: 'Explain my grievance status',
    findLatest: 'Find my latest grievance',
    downloadReceipt: 'Show me how to download a receipt',
    helpForm: 'Help me complete this form',
    explainRequired: 'Explain the required information',
    attachEvidence: 'Show me how to attach evidence',
    changeLang: 'Change language',
    explainPrivacy: 'Explain privacy preferences',
    trackRequest: 'How do I track a grievance?',
    fileNew: 'How do I submit a grievance?',
  },
  hi: {
    explainStatus: 'मेरी शिकायत की स्थिति समझाएं',
    findLatest: 'मेरी नवीनतम शिकायत खोजें',
    downloadReceipt: 'रसीद कैसे डाउनलोड करें दिखाएं',
    helpForm: 'इस फॉर्म को भरने में मदद करें',
    explainRequired: 'आवश्यक जानकारी समझाएं',
    attachEvidence: 'सबूत कैसे जोड़ें दिखाएं',
    changeLang: 'भाषा बदलें',
    explainPrivacy: 'गोपनीयता सेटिंग्स समझाएं',
    trackRequest: 'शिकायत कैसे ट्रैक करें?',
    fileNew: 'नई शिकायत कैसे दर्ज करें?',
  },
  mr: {
    explainStatus: 'माझ्या तक्रारीची स्थिती समजावून सांगा',
    findLatest: 'माझी नवीनतम तक्रार शोधा',
    downloadReceipt: 'पावती कशी डाउनलोड करायची ते दाखवा',
    helpForm: 'हा फॉर्म भरण्यास मदत करा',
    explainRequired: 'आवश्यक माहिती समजावून सांगा',
    attachEvidence: 'पुरावे कसे जोडायचे ते दाखवा',
    changeLang: 'भाषा बदला',
    explainPrivacy: 'गोपनीयता प्राधान्ये समजावून सांगा',
    trackRequest: 'तक्रार कशी ट्रॅक करावी?',
    fileNew: 'नवीन तक्रार कशी नोंदवावी?',
  },
}

/**
 * Derive strictly non-PII page context and adaptive quick actions from route + view query.
 * Never reads form values, grievance descriptions, GPS, or auth tokens.
 */
export function resolveCurrentPageMetadata(
  pathname: string,
  search: string,
  locale: SupportedLocale,
): PageSupportMetadata {
  const params = new URLSearchParams(search)
  const view = params.get('view')
  const l = LABELS[locale] ?? LABELS.en

  if (
    ((pathname === '/' || pathname === '/portal') && view === 'my_grievances') ||
    (pathname.startsWith('/portal/grievances') && view !== 'map' && view !== 'citizen_map')
  ) {
    const isDetailRoute = /^\/portal\/grievances\/[^/]+/.test(pathname)
    return {
      context: {
        route: isDetailRoute ? pathname : '/portal/grievances',
        page_title: isDetailRoute ? 'Grievance Detail' : 'My Grievances',
        help_topic: 'my_grievances',
      },
      guideTargets: ['citizen.nav.my_grievances', 'citizen.grievance_list', 'citizen.download_receipt'],
      quickActions: [
        { id: 'status', label: l.explainStatus, prompt: l.explainStatus },
        { id: 'latest', label: l.findLatest, prompt: l.findLatest },
        {
          id: 'receipt',
          label: l.downloadReceipt,
          prompt: l.downloadReceipt,
          tourId: 'download_receipt',
        },
      ],
    }
  }

  if (
    ((pathname === '/' || pathname === '/portal' || pathname.startsWith('/portal/grievances')) &&
      (view === 'map' || view === 'citizen_map')) ||
    pathname.startsWith('/citizen/map') ||
    pathname.startsWith('/portal/map')
  ) {
    return {
      context: {
        route: '/portal/grievances?view=map',
        page_title: 'Personal Grievance Map',
        help_topic: 'citizen_dashboard',
      },
      guideTargets: ['citizen.nav.my_grievances', 'citizen.map.view_selector'],
      quickActions: [
        { id: 'track', label: l.trackRequest, prompt: l.trackRequest, tourId: 'track_grievance' },
        { id: 'file', label: l.fileNew, prompt: l.fileNew, tourId: 'create_grievance' },
      ],
    }
  }

  if (
    ((pathname === '/' || pathname === '/portal') && view === 'new_grievance') ||
    pathname.startsWith('/portal/report')
  ) {
    return {
      context: {
        route: '/portal/report',
        page_title: 'Submit New Grievance',
        help_topic: 'submit_grievance',
      },
      guideTargets: ['citizen.nav.new_grievance', 'citizen.grievance.submit', 'citizen.upload_evidence'],
      quickActions: [
        { id: 'form', label: l.helpForm, prompt: l.helpForm, tourId: 'create_grievance' },
        { id: 'req', label: l.explainRequired, prompt: l.explainRequired },
        {
          id: 'evidence',
          label: l.attachEvidence,
          prompt: l.attachEvidence,
          tourId: 'upload_evidence',
        },
      ],
    }
  }

  if (
    pathname.startsWith('/citizen/settings') ||
    pathname.startsWith('/citizen/privacy') ||
    pathname.startsWith('/portal/settings')
  ) {
    return {
      context: {
        route: '/portal/settings',
        page_title: 'Citizen Settings & Privacy',
        help_topic: 'privacy_policy',
      },
      guideTargets: ['citizen.language_selector', 'citizen.account.menu', 'citizen.settings.heading'],
      quickActions: [
        { id: 'lang', label: l.changeLang, prompt: l.changeLang, tourId: 'change_language' },
        { id: 'priv', label: l.explainPrivacy, prompt: l.explainPrivacy, tourId: 'privacy_controls' },
      ],
    }
  }

  if (pathname.startsWith('/track')) {
    return {
      context: {
        route: '/track',
        page_title: 'Track Public Grievance',
        help_topic: 'public_track',
      },
      guideTargets: ['citizen.track_reference'],
      quickActions: [
        { id: 'track', label: l.trackRequest, prompt: l.trackRequest, tourId: 'track_grievance' },
        { id: 'file', label: l.fileNew, prompt: l.fileNew, tourId: 'create_grievance' },
      ],
    }
  }

  return {
    context: {
      route: pathname || '/',
      page_title: 'LokSuno Citizen Portal',
      help_topic: 'citizen_dashboard',
    },
    guideTargets: ['citizen.new_grievance', 'citizen.grievance_list', 'citizen.language_selector'],
    quickActions: [
      { id: 'file', label: l.fileNew, prompt: l.fileNew, tourId: 'create_grievance' },
      { id: 'track', label: l.trackRequest, prompt: l.trackRequest, tourId: 'track_grievance' },
      { id: 'lang', label: l.changeLang, prompt: l.changeLang, tourId: 'change_language' },
    ],
  }
}
