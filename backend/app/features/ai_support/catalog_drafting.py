"""Catalog-grounded grievance matching & formal draft synthesis for the Unified LangGraph Agent."""

from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path

from app.features.ai_support.schemas import PrefilledGrievanceDraft

_NAGPUR_TALUKAS: tuple[str, ...] = (
    "Bhiwapur",
    "Hingna",
    "Kalmeshwar",
    "Kamptee",
    "Katol",
    "Kuhi",
    "Mauda",
    "Nagpur",
    "Nagpur Rural",
    "Nagpur Urban",
    "Narkhed",
    "Parseoni",
    "Ramtek",
    "Saoner",
    "Umred",
)

_HOWTO_OR_META_PATTERNS = (
    "how do i submit",
    "how to submit",
    "how do i file",
    "how do i track",
    "how to track",
    "which form",
    "where is the",
    "guide me through",
    "download my grievance receipt",
    "download receipt",
    "sign out",
    "log out",
    "change language",
    "कौन सा फॉर्म",
    "कशी तक्रार",
)

_GENERIC_TITLES = frozenset(
    {
        "civic grievance",
        "civic grievance draft",
        "grievance draft",
        "civic service request",
        "new grievance",
    }
)

_META_PREFIX_RE = re.compile(
    r"^(?:please\s+)?(?:draft|fill)(?:\s+(?:a|the))?\s+grievance"
    r"(?:\s+(?:for\s+me|for\s+this\s+issue))?\s*[:,-]?\s*",
    flags=re.IGNORECASE,
)

_GREETING_RE = re.compile(
    r"^(?:(?:hey|hi|hello|dear|namaste|namaskar)\s*"
    r"(?:loksuno\s*)?(?:sahayak|सहायक|ai|assistant|bot|sir|madam)?\s*[,!.:-]?\s*)+"
    r"(?:so\s+|well\s+|actually\s+|please\s+|plz\s+)?",
    flags=re.IGNORECASE,
)

_KEYWORD_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        (
            "pole",
            "fallen pole",
            "electric pole",
            "wire",
            "cable",
            "exposed",
            "shock",
            "spark",
            "short circuit",
            "transformer",
            "live",
            "power",
            "outage",
            "power cut",
            "blackout",
            "voltage",
            "msedcl",
            "mahavitaran",
            "बिजली",
            "विद्युत",
            "पॉवर",
            "मीटर",
            "खंभा",
            "तार",
            "शॉक",
            "वीज",
            "खांब",
            "कटौती",
        ),
        "C010",
    ),
    (
        (
            "streetlight",
            "street light",
            "lamp",
            "bulb",
            "dark",
            "दिवा",
            "पथदिव्या",
            "पथदीप",
            "स्ट्रीटलाइट",
            "बत्ती",
        ),
        "C009",
    ),
    (
        (
            "pipe",
            "pipeline",
            "leak",
            "leakage",
            "burst",
            "tap",
            "पाणी",
            "पानी",
            "नल",
            "पाईप",
            "रिसाव",
            "गळती",
        ),
        "C003",
    ),
    (
        ("irregular", "no water", "water shortage", "water supply", "पाणीपुरवठा", "दबाव", "दाब"),
        "C004",
    ),
    (("dirty water", "contaminated", "water quality", "दूषित", "गंदा पानी"), "C005"),
    (
        (
            "drain",
            "drainage",
            "sewage",
            "sewer",
            "gutter",
            "waterlog",
            "नाली",
            "गटार",
            "सांडपाणी",
            "तुंबलेले",
            "जलभराव",
        ),
        "C008",
    ),
    (
        ("garbage", "trash", "waste", "collection", "dustbin", "bin", "कचरा", "कूड़ा", "स्वच्छता"),
        "C006",
    ),
    (("open dump", "litter", "garbage dump"), "C007"),
    (
        (
            "pothole",
            "crater",
            "road",
            "highway",
            "asphalt",
            "सड़क",
            "गड्ढा",
            "गड्ढे",
            "खड्डा",
            "खड्डे",
            "रस्ता",
        ),
        "C001",
    ),
    (("footpath", "sidewalk", "pavement", "फुटपाथ"), "C002"),
    (
        (
            "health",
            "hospital",
            "clinic",
            "mosquito",
            "dengue",
            "malaria",
            "स्वास्थ्य",
            "आरोग्य",
            "अस्पताल",
            "रुग्णालय",
            "मच्छर",
            "डास",
        ),
        "C011",
    ),
    (
        (
            "satbara",
            "7/12",
            "mutation",
            "ferfar",
            "khasra",
            "tehsildar",
            "talathi",
            "revenue",
            "सातबारा",
            "७/१२",
            "फेरफार",
            "तहसीलदार",
            "तलाठी",
            "महसूल",
            "राजस्व",
            "दाखला",
        ),
        "C013",
    ),
    (
        (
            "gram panchayat",
            "sarpanch",
            "gram sevak",
            "zilla parishad",
            "ग्रामपंचायत",
            "ग्राम पंचायत",
            "सरपंच",
            "ग्रामसेवक",
        ),
        "C015",
    ),
    (("park", "garden", "playground", "public toilet", "उद्यान", "बगीचा", "शौचालय"), "C016"),
    (
        (
            "women",
            "woman",
            "harassment",
            "anganwadi",
            "महिला",
            "छेडछाड",
            "छेड़छाड",
            "अंगणवाडी",
            "आंगनवाड़ी",
        ),
        "C017",
    ),
    (("child", "minor", "बाल", "शिशु"), "C018"),
    (
        (
            "pension",
            "scholarship",
            "welfare",
            "divyang",
            "पेंशन",
            "निवृत्तीवेतन",
            "शिष्यवृत्ती",
            "छात्रवृत्ति",
            "दिव्यांग",
        ),
        "C019",
    ),
    (("school", "classroom", "teacher", "शाळा", "स्कूल", "विद्यालय", "शिक्षक"), "C020"),
    (
        ("bus", "transport", "bus stop", "traffic", "बस", "वाहतूक", "परिवहन", "बस थांबा", "बस स्टॉप"),
        "C021",
    ),
    (
        (
            "agriculture",
            "farmer",
            "crop",
            "seed",
            "fertilizer",
            "कृषी",
            "कृषि",
            "शेतकरी",
            "किसान",
            "पीक",
            "फसल",
            "बियाणे",
            "बीज",
        ),
        "C022",
    ),
    (("canal", "irrigation", "borewell", "सिंचन", "सिंचाई", "कालवा", "नहर"), "C023"),
    (("veterinary", "cattle", "livestock", "पशु", "पशुपालन", "पशुसंवर्धन", "पशुवैद्यकीय", "जनावरे"), "C024"),
    (("ration", "ration card", "pds", "राशन", "रेशन", "शिधापत्रिका", "धान्य"), "C025"),
    (
        (
            "corrupt",
            "bribe",
            "harass",
            "threat",
            "safety",
            "police",
            "disturbance",
            "nuisance",
            "shouting",
            "crowd",
            "fight",
            "quarrel",
            "noise",
            "रिश्वत",
            "लाच",
            "भ्रष्टाचार",
            "धमकी",
            "हंगामा",
            "गोंधळ",
            "भांडण",
            "पोलीस",
            "पुलिस",
        ),
        "C026",
    ),
    (
        (
            "disaster",
            "flood",
            "storm",
            "cyclone",
            "earthquake",
            "landslide",
            "आपत्ती",
            "आपदा",
            "पूर",
            "बाढ़",
            "वादळ",
            "तूफान",
            "भूकंप",
        ),
        "C027",
    ),
    (("wrong department", "reroute", "गलत विभाग", "चुकीचा विभाग"), "C028"),
)

_FALLBACK_CATALOG: list[dict[str, str]] = [
    {
        "category_id": "C001",
        "category_name": "Roads and Infrastructure",
        "subcategory": "Potholes / damaged roads",
        "department_name": "Public Works Department",
        "sla_days": "5",
        "default_priority": "HIGH",
    },
    {
        "category_id": "C003",
        "category_name": "Water Supply",
        "subcategory": "Pipeline leakage",
        "department_name": "Water Supply Department",
        "sla_days": "3",
        "default_priority": "HIGH",
    },
    {
        "category_id": "C006",
        "category_name": "Sanitation and Waste",
        "subcategory": "Missed waste collection",
        "department_name": "Sanitation Department",
        "sla_days": "2",
        "default_priority": "MEDIUM",
    },
    {
        "category_id": "C008",
        "category_name": "Drainage and Flooding",
        "subcategory": "Blocked drainage",
        "department_name": "Sanitation Department",
        "sla_days": "2",
        "default_priority": "HIGH",
    },
    {
        "category_id": "C009",
        "category_name": "Street Lighting and Electricity",
        "subcategory": "Streetlight not working",
        "department_name": "Electricity Distribution Department",
        "sla_days": "5",
        "default_priority": "MEDIUM",
    },
    {
        "category_id": "C010",
        "category_name": "Street Lighting and Electricity",
        "subcategory": "Exposed wire / electrical hazard",
        "department_name": "Electricity Distribution Department",
        "sla_days": "1",
        "default_priority": "CRITICAL",
    },
]


@lru_cache(maxsize=1)
def load_category_master_rows() -> tuple[dict[str, str], ...]:
    """Load official Category Master rows from CSV cleanly without failing if missing."""
    csv_path = (
        Path(__file__).resolve().parents[4] / "data" / "source" / "grievance_category_master.csv"
    )
    if not csv_path.exists():
        return tuple(_FALLBACK_CATALOG)
    rows: list[dict[str, str]] = []
    try:
        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                cid = (row.get("category_id") or "").strip()
                cname = (row.get("category") or "").strip()
                sub = (row.get("subcategory") or "").strip()
                dept = (row.get("responsible_department") or "").strip()
                if cid and cname and sub:
                    rows.append(
                        {
                            "category_id": cid,
                            "category_name": cname,
                            "subcategory": sub,
                            "department_name": dept,
                            "sla_days": (row.get("sla_days") or "").strip(),
                            "default_priority": (row.get("default_priority") or "MEDIUM").strip(),
                        }
                    )
    except OSError:
        return tuple(_FALLBACK_CATALOG)
    return tuple(rows) if rows else tuple(_FALLBACK_CATALOG)


def lookup_grievance_categories(query: str, limit: int = 5) -> list[dict[str, str]]:
    """Search Category Master rows matching a user query or department keyword."""
    rows = load_category_master_rows()
    q = query.strip().lower()
    if not q:
        return list(rows[:limit])
    matched_rule_ids: list[str] = []
    for keywords, cid in _KEYWORD_RULES:
        if any(kw in q for kw in keywords):
            matched_rule_ids.append(cid)

    _generic_loc_tokens = {
        "street",
        "home",
        "near",
        "main",
        "lane",
        "nagar",
        "colony",
        "ward",
        "area",
        "chowk",
        "gate",
    }
    scored: list[tuple[int, dict[str, str]]] = []
    tokens = [
        tok for tok in re.split(r"\W+", q) if len(tok) >= 3 and tok not in _generic_loc_tokens
    ]
    for row in rows:
        score = 12 if row["category_id"] in matched_rule_ids else 0
        haystack = f"{row['category_name']} {row['subcategory']} {row['department_name']}".lower()
        for tok in tokens:
            if tok in row["subcategory"].lower():
                score += 5
            elif tok in row["category_name"].lower():
                score += 4
            elif tok in haystack:
                score += 2
        if score > 0:
            scored.append((score, row))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [r for _, r in scored[:limit]] if scored else list(rows[:limit])


def match_category_for_issue(
    issue_text: str,
    category_hint: str = "",
) -> dict[str, str] | None:
    """Resolve the single best official Category Master row for an issue description."""
    combined = f"{issue_text} {category_hint}".strip()
    matches = lookup_grievance_categories(combined, limit=1)
    return matches[0] if matches else None


def detect_taluka_hint(text: str) -> str:
    """Detect Nagpur district Taluka names if mentioned in citizen text or locality."""
    lower = text.lower()
    for taluka in _NAGPUR_TALUKAS:
        if taluka.lower() in lower:
            return taluka
    return ""


_INTERNAL_DRAFT_PROMPT_RE = re.compile(
    r'draft\s+a\s+formal\s+grievance\s+for\s+this\s+civic\s+issue:\s*"([^"]*)"'
    r"(?:\s*\.?\s*format\s+strictly\s+with\s+.*)?",
    re.IGNORECASE | re.DOTALL,
)
_FORMAT_STRICTLY_RE = re.compile(
    r"\.?\s*format\s+strictly\s+with\s+\*\*title:\*\*.*$",
    re.IGNORECASE | re.DOTALL,
)


def strip_conversational_meta(raw_text: str) -> str:
    """Remove Sahayak greetings, internal prompt wrappers, and meta-drafting prefixes."""
    unwrapped = _INTERNAL_DRAFT_PROMPT_RE.sub(r"\1", raw_text.strip())
    unwrapped = _FORMAT_STRICTLY_RE.sub("", unwrapped).strip()
    step1 = _META_PREFIX_RE.sub("", unwrapped).strip()
    step2 = _GREETING_RE.sub("", step1).strip()
    chosen = step2 or step1
    if not chosen:
        return ""
    return chosen[0].upper() + chosen[1:]


def is_civic_problem_text(raw_text: str) -> bool:
    """Return True when text describes an actual civic issue rather than a navigation query."""
    lower = raw_text.strip().lower()
    if len(lower) < 6:
        return False
    if any(phrase in lower for phrase in _HOWTO_OR_META_PATTERNS):
        return False
    if any(kw in lower for keywords, _ in _KEYWORD_RULES for kw in keywords):
        return True
    return bool(
        re.search(
            r"\b(fallen|broken|damaged|blocked|overflowing|burst|not working|"
            r"hazard|leak|garbage|sewer|outage|no water|no power|complaint)\b",
            lower,
        )
    )


def _build_formal_title(cleaned_issue: str) -> str:
    lower = cleaned_issue.lower()
    if re.search(r"(electric|power|msedcl).*pole|pole.*(fall|broken|damage)|fallen.*pole", lower):
        return "Dangerous fallen electric pole hazard blocking the street"
    if re.search(r"(exposed|live|hanging|broken).*(wire|cable)|shock|spark", lower):
        return "Exposed electrical wire and public safety hazard"
    if re.search(r"streetlight|street\s*light|lamp.*not working", lower):
        return "Non-functional street lights causing dark roadway hazard"
    if re.search(r"pipe.*leak|leak.*pipe|burst.*pipe|water.*leak", lower):
        return "Water pipeline leakage and supply wastage complaint"
    if re.search(r"drain|sewage|gutter|overflow|waterlog", lower):
        return "Blocked drainage and sewage overflow in residential area"
    if re.search(r"pothole|damaged road|broken road|crater", lower):
        return "Damaged road surface and severe pothole hazard"
    if re.search(r"garbage|waste|litter|trash|dump", lower):
        return "Uncollected garbage and solid waste accumulation complaint"
    first_clause = re.split(r"[.!?\n]", cleaned_issue)[0].strip() or cleaned_issue
    trimmed = first_clause[:110].strip()
    return f"{trimmed[0].upper()}{trimmed[1:]}" if trimmed else "Civic grievance report"


def _build_formal_description(cleaned_issue: str, locality: str = "") -> str:
    lower = cleaned_issue.lower()
    loc_phrase = f" near {locality.strip()}" if locality.strip() else ""
    if re.search(r"(electric|power|msedcl).*pole|pole.*(fall|broken|damage)|fallen.*pole", lower):
        return (
            f"An electric pole has fallen down in our street{loc_phrase}, creating a severe public "
            "safety hazard for residents, pedestrians, and vehicles due to potential live wires "
            "and road obstruction. Immediate site inspection, power isolation if needed, and safe "
            "removal/restoration by the Electricity Distribution Department are urgently requested."
        )
    if re.search(r"(exposed|live|hanging|broken).*(wire|cable)|shock|spark", lower):
        return (
            f"Exposed or hanging electrical wiring has been reported{loc_phrase}, posing an "
            "immediate risk of electrocution or short-circuit hazard. Urgent repair and electrical "
            "safety intervention by the Electricity Distribution Department are requested."
        )
    if re.search(r"pipe.*leak|leak|burst.*pipe", lower):
        return (
            f"A drinking water pipeline leakage has been observed{loc_phrase} ({cleaned_issue}), "
            "causing continuous water wastage, low supply pressure, and road waterlogging. "
            "Immediate pipeline repair by the Water Supply Department is requested."
        )
    if re.search(r"drain|sewage|gutter|overflow|waterlog", lower):
        return (
            f"Blocked drainage and sewage overflow have been reported{loc_phrase} "
            f"({cleaned_issue}), creating unhygienic conditions and health risks for residents. "
            "Urgent desilting and clearance by the Sanitation Department are requested."
        )
    if re.search(r"pothole|damaged road|broken road|crater", lower):
        return (
            f"Severe road surface damage and potholes exist{loc_phrase} ({cleaned_issue}), "
            "creating traffic hazards and risking accidents for daily commuters. "
            "Urgent road repair by the Public Works Department is requested."
        )
    return (
        f"Civic grievance reported{loc_phrase}: {cleaned_issue.rstrip('.')}. "
        "Requesting urgent inspection and resolution from the concerned department."
    )


def synthesize_unified_grievance_draft(
    raw_text: str,
    *,
    existing_draft: PrefilledGrievanceDraft | None = None,
    locality: str = "",
) -> PrefilledGrievanceDraft | None:
    """Build or enrich a structured PrefilledGrievanceDraft grounded in Category Master."""
    cleaned = strip_conversational_meta(raw_text)
    if existing_draft is None and not is_civic_problem_text(raw_text):
        return None

    existing_cat_id = (
        existing_draft.category_id.strip().lower()
        if existing_draft and existing_draft.category_id
        else ""
    )
    matched_cat: dict[str, str] | None = None
    if existing_cat_id:
        matched_cat = next(
            (r for r in load_category_master_rows() if r["category_id"].lower() == existing_cat_id),
            None,
        )
    if matched_cat is None:
        matched_cat = match_category_for_issue(
            cleaned or raw_text,
            category_hint=(existing_draft.category_hint if existing_draft else ""),
        )

    resolved_locality = (
        (existing_draft.locality.strip() if existing_draft and existing_draft.locality else "")
        or locality.strip()
    )[:200]
    taluka_hint = (
        (
            existing_draft.taluka_hint.strip()
            if existing_draft and existing_draft.taluka_hint
            else ""
        )
        or (
            existing_draft.taluka_name.strip()
            if existing_draft and existing_draft.taluka_name
            else ""
        )
        or detect_taluka_hint(f"{raw_text} {resolved_locality}")
    )[:80]

    raw_title = existing_draft.title.strip() if existing_draft and existing_draft.title else ""
    title = (
        raw_title
        if raw_title and raw_title.lower() not in _GENERIC_TITLES and len(raw_title) >= 8
        else _build_formal_title(cleaned or raw_text)
    )[:160]

    raw_desc = (
        existing_draft.description.strip() if existing_draft and existing_draft.description else ""
    )
    is_lazy_echo = (
        not raw_desc or len(raw_desc) < 40 or raw_desc.lower() == raw_text.strip().lower()
    )
    description = (
        _build_formal_description(cleaned or raw_text, resolved_locality)
        if is_lazy_echo
        else raw_desc
    )[:2000]

    category_hint = (
        (matched_cat["category_name"] if matched_cat else "")
        or (existing_draft.category_hint if existing_draft else "")
        or "Municipal Services"
    )[:80]

    updates: dict[str, str] = {
        "title": title,
        "description": description,
        "category_hint": category_hint,
        "locality": resolved_locality,
        "category_id": (
            (matched_cat["category_id"] if matched_cat else "")
            or (existing_draft.category_id if existing_draft else "")
        ),
        "category_name": (
            (matched_cat["category_name"] if matched_cat else "")
            or (existing_draft.category_name if existing_draft else "")
            or category_hint
        ),
        "subcategory": (
            (matched_cat["subcategory"] if matched_cat else "")
            or (existing_draft.subcategory if existing_draft else "")
        ),
        "department_name": (
            (matched_cat["department_name"] if matched_cat else "")
            or (existing_draft.department_name if existing_draft else "")
        ),
        "taluka_hint": taluka_hint,
        "taluka_name": (
            (existing_draft.taluka_name if existing_draft and existing_draft.taluka_name else "")
            or taluka_hint
        ),
    }
    if existing_draft is not None:
        return existing_draft.model_copy(update=updates)
    return PrefilledGrievanceDraft(**updates)  # type: ignore[arg-type]
