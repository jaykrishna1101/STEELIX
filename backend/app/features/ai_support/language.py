"""Multilingual language detection, switching, and transliteration helpers (A04)."""

from __future__ import annotations

import re

from app.features.ai_support.schemas import SupportedLocale

_MARATHI_DEVANAGARI = frozenset(
    {
        "माझ्या",
        "माझी",
        "माझा",
        "तक्रार",
        "तक्रारी",
        "कशी",
        "कसे",
        "आहे",
        "आहेत",
        "नाही",
        "सांगा",
        "पाणी",
        "काय",
    }
)
_HINDI_DEVANAGARI = frozenset(
    {"मेरा", "मेरी", "मेरे", "शिकायत", "कैसे", "कैसी", "है", "हैं", "नहीं", "बताएं", "पानी", "क्या", "दर्ज"}
)
_MARATHI_ROMAN = frozenset({"takrar", "kase", "kashi", "ahe", "aahe", "mahiti", "marathi", "tumhi"})
_HINDI_ROMAN = frozenset(
    {"shikayat", "kaise", "kahan", "kyun", "mera", "meri", "pani", "hindi", "kare", "batao"}
)

_SWITCH_PATTERNS: tuple[tuple[re.Pattern[str], SupportedLocale], ...] = (
    (re.compile(r"\b(in\s+marathi|marathi\s+me|marathi\s+madhe|मराठीत|मराठी\s+मध्ये)\b", re.I), "mr"),
    (re.compile(r"\b(in\s+hindi|hindi\s+me|hindi\s+mein|हिंदी\s+में|हिन्दी\s+में)\b", re.I), "hi"),
    (re.compile(r"\b(in\s+english|switch\s+to\s+english|अंग्रेजी\s+में|इंग्रजीमध्ये)\b", re.I), "en"),
)


def detect_explicit_language_switch(text: str) -> SupportedLocale | None:
    """Detect an explicit citizen request to switch conversation language."""
    for pattern, locale in _SWITCH_PATTERNS:
        if pattern.search(text):
            return locale
    return None


def detect_utterance_language(
    text: str,
    *,
    fallback: SupportedLocale = "en",
) -> SupportedLocale:
    """Detect English, Hindi, or Marathi from Devanagari or transliterated input."""
    explicit = detect_explicit_language_switch(text)
    if explicit is not None:
        return explicit

    tokens = set(re.findall(r"[\w\u0900-\u097F]+", text.lower()))
    mr_dev = len(tokens & _MARATHI_DEVANAGARI)
    hi_dev = len(tokens & _HINDI_DEVANAGARI)
    if mr_dev > hi_dev and mr_dev > 0:
        return "mr"
    if hi_dev > mr_dev and hi_dev > 0:
        return "hi"

    has_devanagari = bool(re.search(r"[\u0900-\u097F]", text))
    if has_devanagari:
        # Marathi uses ळ/ऱ frequently or fallback if session preference is mr
        if "ळ" in text or "ऱ" in text or fallback == "mr":
            return "mr"
        return "hi"

    mr_rom = len(tokens & _MARATHI_ROMAN)
    hi_rom = len(tokens & _HINDI_ROMAN)
    if mr_rom > hi_rom and mr_rom > 0:
        return "mr"
    if hi_rom > mr_rom and hi_rom > 0:
        return "hi"
    return fallback
