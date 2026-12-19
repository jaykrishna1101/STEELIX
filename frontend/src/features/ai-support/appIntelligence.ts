export type AppElementType =
  | 'button'
  | 'link'
  | 'input'
  | 'select'
  | 'checkbox'
  | 'tab'
  | 'heading'
  | 'text'
  | 'icon'
  | 'dialog'
  | 'table'
  | 'status'
  | 'map'
  | 'validation'

export interface AppElementMetadata {
  element_id: string
  accessible_name: string
  element_type: AppElementType
  purpose: string
  page: string
  feature: string
  available_interaction: string
  prerequisites: string[]
  expected_outcome: string
  required_permissions: 'public' | 'authenticated_citizen'
  help_text: string
}

const REGISTRY: Record<string, AppElementMetadata> = {
  'citizen.nav.dashboard': {
    element_id: 'citizen.nav.dashboard',
    accessible_name: 'Dashboard',
    element_type: 'link',
    purpose: 'Navigate to the main Citizen Portal overview.',
    page: '/',
    feature: 'Navigation',
    available_interaction: 'click',
    prerequisites: [],
    expected_outcome: 'Route / is rendered showing citizen overview.',
    required_permissions: 'public',
    help_text: 'Returns to the main LokSuno citizen home view.',
  },
  'citizen.nav.new_grievance': {
    element_id: 'citizen.nav.new_grievance',
    accessible_name: 'New Grievance',
    element_type: 'link',
    purpose: 'Open the municipal grievance submission form.',
    page: '/',
    feature: 'Grievance Submission',
    available_interaction: 'click',
    prerequisites: ['Signed-in citizen account'],
    expected_outcome: 'Route /portal?view=new_grievance opens with the grievance form.',
    required_permissions: 'authenticated_citizen',
    help_text: 'Opens the standard grievance intake form.',
  },
  'citizen.nav.my_grievances': {
    element_id: 'citizen.nav.my_grievances',
    accessible_name: 'My Grievances',
    element_type: 'link',
    purpose: 'View, filter, and manage your submitted grievances.',
    page: '/',
    feature: 'Grievance Tracking',
    available_interaction: 'click',
    prerequisites: ['Signed-in citizen account'],
    expected_outcome: 'Route /portal?view=my_grievances opens showing your grievance list.',
    required_permissions: 'authenticated_citizen',
    help_text: 'Shows your submitted grievances, status history, and PDF receipts.',
  },
  'citizen.nav.profile': {
    element_id: 'citizen.nav.profile',
    accessible_name: 'Profile',
    element_type: 'link',
    purpose: 'Open and edit your citizen profile details.',
    page: '/',
    feature: 'Citizen Profile',
    available_interaction: 'click',
    prerequisites: ['Signed-in citizen account'],
    expected_outcome: 'Route /portal?view=profile opens with profile settings.',
    required_permissions: 'authenticated_citizen',
    help_text: 'Update your display name and preferred language.',
  },
  'citizen.nav.citizen_map': {
    element_id: 'citizen.nav.citizen_map',
    accessible_name: 'Map View',
    element_type: 'link',
    purpose: 'Explore civic map layers and taluka jurisdiction boundaries.',
    page: '/citizen/map',
    feature: 'Citizen Map',
    available_interaction: 'click',
    prerequisites: ['Signed-in citizen account'],
    expected_outcome: 'Route /citizen/map opens with interactive map layers.',
    required_permissions: 'authenticated_citizen',
    help_text: 'Displays area-level map layers and jurisdiction boundaries.',
  },
  'citizen.nav.settings': {
    element_id: 'citizen.nav.settings',
    accessible_name: 'Settings',
    element_type: 'link',
    purpose: 'Manage notification preferences, privacy controls, and accessibility.',
    page: '/citizen/settings',
    feature: 'Settings & Privacy',
    available_interaction: 'click',
    prerequisites: [],
    expected_outcome: 'Route /citizen/settings opens.',
    required_permissions: 'public',
    help_text: 'Configure notifications, consent, and display preferences.',
  },
  'citizen.language_selector': {
    element_id: 'citizen.language_selector',
    accessible_name: 'Language Selector',
    element_type: 'select',
    purpose: 'Switch the LokSuno portal interface language (English, Hindi, Marathi).',
    page: '*',
    feature: 'Multilingual Support',
    available_interaction: 'select_option',
    prerequisites: [],
    expected_outcome: 'Portal labels and headings update to the chosen language.',
    required_permissions: 'public',
    help_text: 'Choose English, हिन्दी, or मराठी.',
  },
  'citizen.emergency_112': {
    element_id: 'citizen.emergency_112',
    accessible_name: 'Call 112',
    element_type: 'link',
    purpose: 'Dial national emergency services (112) directly via device dialler.',
    page: '*',
    feature: 'Emergency Call 112',
    available_interaction: 'click',
    prerequisites: [],
    expected_outcome: 'Device dialler opens tel:112 without routing through AI.',
    required_permissions: 'public',
    help_text: 'Use immediately for fire, police, medical, or life-safety emergencies.',
  },
  'citizen.track_reference_input': {
    element_id: 'citizen.track_reference_input',
    accessible_name: 'Tracking Reference',
    element_type: 'input',
    purpose: 'Enter a public grievance tracking reference (e.g. LS-2026-0001).',
    page: '/track',
    feature: 'Public Tracking',
    available_interaction: 'type',
    prerequisites: [],
    expected_outcome: 'Tracking reference field becomes valid for lookup.',
    required_permissions: 'public',
    help_text: 'Enter the reference code from your submission receipt.',
  },
  'citizen.track_submit': {
    element_id: 'citizen.track_submit',
    accessible_name: 'Track Status',
    element_type: 'button',
    purpose: 'Look up public status of a grievance by tracking reference.',
    page: '/track',
    feature: 'Public Tracking',
    available_interaction: 'click',
    prerequisites: ['Valid tracking reference entered'],
    expected_outcome: 'Public status summary is displayed.',
    required_permissions: 'public',
    help_text: 'Fetches non-sensitive status for the entered reference.',
  },
  'citizen.submit_grievance': {
    element_id: 'citizen.submit_grievance',
    accessible_name: 'Submit Grievance',
    element_type: 'button',
    purpose: 'Submit the completed municipal grievance form.',
    page: '/portal?view=new_grievance',
    feature: 'Grievance Submission',
    available_interaction: 'click',
    prerequisites: ['Category selected', 'Title & description filled', 'Location provided'],
    expected_outcome: 'Backend creates grievance and returns tracking reference & PDF receipt.',
    required_permissions: 'authenticated_citizen',
    help_text: 'Review all required fields before clicking Submit.',
  },
  'citizen.upload_evidence': {
    element_id: 'citizen.upload_evidence',
    accessible_name: 'Upload Evidence',
    element_type: 'input',
    purpose: 'Attach up to 5 supporting files (JPEG, PNG, WEBP, PDF, max 10 MB each).',
    page: '/portal?view=new_grievance',
    feature: 'Evidence Upload',
    available_interaction: 'upload',
    prerequisites: ['Signed-in citizen account'],
    expected_outcome: 'Selected files are staged and validated for upload.',
    required_permissions: 'authenticated_citizen',
    help_text: 'Optional supporting photos or PDFs for your grievance.',
  },
  'citizen.download_receipt': {
    element_id: 'citizen.download_receipt',
    accessible_name: 'Download PDF Receipt',
    element_type: 'button',
    purpose: 'Download the official PDF acknowledgement receipt for a grievance.',
    page: '/portal?view=my_grievances',
    feature: 'Grievance Receipts',
    available_interaction: 'click',
    prerequisites: ['Grievance selected in My Grievances'],
    expected_outcome: 'Browser downloads the PDF acknowledgement receipt.',
    required_permissions: 'authenticated_citizen',
    help_text: 'Saves a localized PDF receipt for your records.',
  },
}

/**
 * Extensible registration hook: new LokSuno features can register semantic metadata
 * without modifying the guidance agent or planner.
 */
export function registerAppElements(elements: AppElementMetadata[]): void {
  for (const el of elements) {
    REGISTRY[el.element_id] = el
  }
}

export function getRegisteredAppElement(elementId: string): AppElementMetadata | undefined {
  return REGISTRY[elementId]
}

export function listAllRegisteredAppElements(): AppElementMetadata[] {
  return Object.values(REGISTRY)
}
