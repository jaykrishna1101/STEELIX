import type { SupportedLocale } from './supportTypes'

export interface TourStepDefinition {
  targetId: string
  route: string
  title: Record<SupportedLocale, string>
  description: Record<SupportedLocale, string>
  waitForInteraction?: boolean
  consequentialNotice?: Record<SupportedLocale, string>
}

export interface ApprovedTourDefinition {
  tourId: string
  requiresAuth: boolean
  steps: TourStepDefinition[]
}

export const APPROVED_TOURS: Record<string, ApprovedTourDefinition> = {
  login_register: {
    tourId: 'login_register',
    requiresAuth: false,
    steps: [
      {
        targetId: 'citizen.nav.dashboard',
        route: '/login',
        title: {
          en: 'Citizen Sign In & Registration',
          hi: 'नागरिक साइन-इन और पंजीकरण',
          mr: 'नागरिक साइन-इन व नोंदणी',
        },
        description: {
          en: 'Sign in with your email Magic Link or register a citizen account to submit and track personal grievances.',
          hi: 'व्यक्तिगत शिकायतें दर्ज करने और ट्रैक करने के लिए ईमेल मैजिक लिंक से साइन इन करें।',
          mr: 'वैयक्तिक तक्रारी नोंदवण्यासाठी व ट्रॅक करण्यासाठी ईमेल मॅजिक लिंकने साइन इन करा.',
        },
      },
    ],
  },
  create_grievance: {
    tourId: 'create_grievance',
    requiresAuth: true,
    steps: [
      {
        targetId: 'citizen.nav.new_grievance',
        route: '/portal/report',
        title: {
          en: 'Open New Grievance Form',
          hi: 'नई शिकायत फॉर्म खोलें',
          mr: 'नवीन तक्रार फॉर्म उघडा',
        },
        description: {
          en: 'Use New Grievance in the navigation bar to open the standard municipal grievance submission form.',
          hi: 'मानक शिकायत दर्ज करने का फॉर्म खोलने के लिए नेविगेशन में New Grievance पर क्लिक करें।',
          mr: 'तक्रार नोंदवण्याचा मानक फॉर्म उघडण्यासाठी New Grievance वर क्लिक करा.',
        },
        consequentialNotice: {
          en: 'You will review and submit the grievance yourself.',
          hi: 'शिकायत सबमिट करने का अंतिम नियंत्रण आपके पास रहेगा।',
          mr: 'तक्रार सबमिट करण्याचा अंतिम निर्णय तुमचाच असेल.',
        },
      },
    ],
  },
  upload_evidence: {
    tourId: 'upload_evidence',
    requiresAuth: true,
    steps: [
      {
        targetId: 'citizen.nav.new_grievance',
        route: '/portal/report',
        title: {
          en: 'Attach Supporting Evidence',
          hi: 'सहायक सबूत संलग्न करें',
          mr: 'सहाय्यक पुरावे जोडा',
        },
        description: {
          en: 'In the New Grievance form, attach up to 5 JPEG, PNG, WEBP, or PDF files (max 10 MB each).',
          hi: 'फॉर्म में अधिकतम 5 JPEG, PNG, WEBP या PDF फाइलें (प्रत्येक अधिकतम 10 MB) जोड़ें।',
          mr: 'फॉर्ममध्ये कमाल 5 JPEG, PNG, WEBP किंवा PDF फायली (प्रत्येकी कमाल 10 MB) जोडा.',
        },
      },
    ],
  },
  provide_location: {
    tourId: 'provide_location',
    requiresAuth: true,
    steps: [
      {
        targetId: 'citizen.nav.new_grievance',
        route: '/portal/report',
        title: {
          en: 'Select Location & Jurisdiction',
          hi: 'स्थान और क्षेत्र चुनें',
          mr: 'ठिकाण व कार्यक्षेत्र निवडा',
        },
        description: {
          en: 'Choose your taluka jurisdiction and pin the issue location on the map.',
          hi: 'अपना तालुका चुनें और मानचित्र पर समस्या का स्थान पिन करें।',
          mr: 'तुमचा तालुका निवडा आणि नकाशावर समस्येचे ठिकाण पिन करा.',
        },
      },
    ],
  },
  track_grievance: {
    tourId: 'track_grievance',
    requiresAuth: false,
    steps: [
      {
        targetId: 'citizen.nav.my_grievances',
        route: '/track',
        title: {
          en: 'Track Grievance Status',
          hi: 'शिकायत की स्थिति ट्रैक करें',
          mr: 'तक्रारीची स्थिती ट्रॅक करा',
        },
        description: {
          en: 'Enter your tracking reference on /track or open My Grievances when signed in.',
          hi: '/track पर अपना ट्रैकिंग रेफरेंस दर्ज करें या साइन इन करके My Grievances खोलें।',
          mr: '/track वर तुमचा ट्रॅकिंग संदर्भ टाका किंवा साइन इन करून My Grievances उघडा.',
        },
      },
    ],
  },
  filter_grievances: {
    tourId: 'filter_grievances',
    requiresAuth: true,
    steps: [
      {
        targetId: 'citizen.nav.my_grievances',
        route: '/portal/grievances',
        title: {
          en: 'Search & Filter Your Grievances',
          hi: 'अपनी शिकायतें खोजें और फ़िल्टर करें',
          mr: 'तुमच्या तक्रारी शोधा व फिल्टर करा',
        },
        description: {
          en: 'Open My Grievances to filter by status (Under Review, In Progress, Resolved, Closed).',
          hi: 'स्थिति के अनुसार शिकायतें फ़िल्टर करने के लिए My Grievances खोलें।',
          mr: 'स्थितीनुसार तक्रारी फिल्टर करण्यासाठी My Grievances उघडा.',
        },
      },
    ],
  },
  grievance_details: {
    tourId: 'grievance_details',
    requiresAuth: true,
    steps: [
      {
        targetId: 'citizen.nav.my_grievances',
        route: '/portal/grievances',
        title: {
          en: 'View Grievance Details & Timeline',
          hi: 'शिकायत विवरण और समयरेखा देखें',
          mr: 'तक्रारीचा तपशील व टाइमलाइन पहा',
        },
        description: {
          en: 'Select any grievance in My Grievances to view status history, SLA due date, and officer messages.',
          hi: 'स्थिति इतिहास, SLA तिथि और अधिकारी संदेश देखने के लिए किसी भी शिकायत को चुनें।',
          mr: 'स्थिती इतिहास, SLA तारीख व अधिकाऱ्यांचे संदेश पाहण्यासाठी तक्रार निवडा.',
        },
      },
    ],
  },
  download_receipt: {
    tourId: 'download_receipt',
    requiresAuth: true,
    steps: [
      {
        targetId: 'citizen.nav.my_grievances',
        route: '/portal/grievances',
        title: {
          en: 'Download Acknowledgement PDF Receipt',
          hi: 'PDF रसीद डाउनलोड करें',
          mr: 'PDF पावती डाउनलोड करा',
        },
        description: {
          en: 'Open My Grievances, select your grievance, and click Download PDF Receipt.',
          hi: 'My Grievances में अपनी शिकायत चुनें और Download PDF Receipt पर क्लिक करें।',
          mr: 'My Grievances मध्ये तक्रार निवडा आणि Download PDF Receipt वर क्लिक करा.',
        },
      },
    ],
  },
  view_notifications: {
    tourId: 'view_notifications',
    requiresAuth: true,
    steps: [
      {
        targetId: 'citizen.account.menu',
        route: '/portal/settings',
        title: {
          en: 'View Notifications & Alerts',
          hi: 'सूचनाएं और अलर्ट देखें',
          mr: 'सूचना व अलर्ट पहा',
        },
        description: {
          en: 'Manage your notification preferences and view updates in Citizen Settings.',
          hi: 'Citizen Settings में अपनी सूचना प्राथमिकताएं और अपडेट देखें।',
          mr: 'Citizen Settings मध्ये तुमच्या सूचना प्राधान्ये व अपडेट्स पहा.',
        },
      },
    ],
  },
  resolution_feedback: {
    tourId: 'resolution_feedback',
    requiresAuth: true,
    steps: [
      {
        targetId: 'citizen.nav.my_grievances',
        route: '/portal/grievances',
        title: {
          en: 'Submit Feedback or Dispute Review',
          hi: 'प्रतिक्रिया दें या विवाद समीक्षा का अनुरोध करें',
          mr: 'अभिप्राय द्या किंवा पुनरावलोकनाची विनंती करा',
        },
        description: {
          en: 'For a resolved grievance, use the Resolution Feedback panel to rate the outcome or request a dispute review.',
          hi: 'समाधान की गई शिकायत के लिए फीडबैक दें या विवाद समीक्षा का अनुरोध करें।',
          mr: 'निकाली निघालेल्या तक्रारीसाठी अभिप्राय द्या किंवा पुनरावलोकनाची विनंती करा.',
        },
      },
    ],
  },
  change_language: {
    tourId: 'change_language',
    requiresAuth: false,
    steps: [
      {
        targetId: 'citizen.language_selector',
        route: '/',
        title: {
          en: 'Change Portal Language',
          hi: 'पोर्टल की भाषा बदलें',
          mr: 'पोर्टलची भाषा बदला',
        },
        description: {
          en: 'Use this language selector to switch between English, Hindi, and Marathi.',
          hi: 'अंग्रेजी, हिंदी और मराठी के बीच स्विच करने के लिए इस भाषा चयनकर्ता का उपयोग करें।',
          mr: 'इंग्रजी, हिंदी आणि मराठी या भाषांमध्ये बदलण्यासाठी येथे क्लिक करा.',
        },
      },
    ],
  },
  edit_profile: {
    tourId: 'edit_profile',
    requiresAuth: true,
    steps: [
      {
        targetId: 'citizen.account.menu',
        route: '/portal/settings?section=profile',
        title: {
          en: 'Edit Your Citizen Profile',
          hi: 'अपनी नागरिक प्रोफ़ाइल संपादित करें',
          mr: 'तुमची नागरिक प्रोफाइल संपादित करा',
        },
        description: {
          en: 'Open Profile to update your display name and preferred language.',
          hi: 'अपना नाम और पसंदीदा भाषा अपडेट करने के लिए Profile खोलें।',
          mr: 'तुमचे नाव व पसंतीची भाषा अद्ययावत करण्यासाठी Profile उघडा.',
        },
      },
    ],
  },
  privacy_controls: {
    tourId: 'privacy_controls',
    requiresAuth: false,
    steps: [
      {
        targetId: 'citizen.account.menu',
        route: '/portal/settings',
        title: {
          en: 'Manage Settings & Privacy Controls',
          hi: 'सेटिंग्स और गोपनीयता नियंत्रण प्रबंधित करें',
          mr: 'सेटिंग्ज व गोपनीयता नियंत्रणे व्यवस्थापित करा',
        },
        description: {
          en: 'Review consent, accessibility, and privacy preferences in Citizen Settings.',
          hi: 'Citizen Settings में सहमति, सुलभता और गोपनीयता प्राथमिकताएं देखें।',
          mr: 'Citizen Settings मध्ये संमती, सुलभता व गोपनीयता प्राधान्ये पहा.',
        },
      },
    ],
  },
  citizen_map: {
    tourId: 'citizen_map',
    requiresAuth: true,
    steps: [
      {
        targetId: 'citizen.nav.my_grievances',
        route: '/portal/grievances?view=map',
        title: {
          en: 'Explore the Citizen Map View',
          hi: 'नागरिक मानचित्र दृश्य देखें',
          mr: 'नागरिक नकाशा पहा',
        },
        description: {
          en: 'Open Map View to inspect area-level civic layers and jurisdiction boundaries.',
          hi: 'क्षेत्र-स्तरीय नागरिक परतें और सीमाएं देखने के लिए Map View खोलें।',
          mr: 'परिसर पातळीवरील माहिती पाहण्यासाठी Map View उघडा.',
        },
      },
    ],
  },
}
