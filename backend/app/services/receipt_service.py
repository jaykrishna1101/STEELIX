"""Server-side PDF acknowledgement receipt generator for LokSuno citizen grievances."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fpdf import FPDF

from app.schemas.citizen import (
    CitizenProfileResponse,
    GrievanceDetailResponse,
    LanguageCode,
)

_IST = ZoneInfo("Asia/Kolkata")
_ASSETS_FONTS_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
_WINDOWS_NIRMALA_TTC = Path(r"C:\Windows\Fonts\Nirmala.ttc")

_NAVY_RGB = (15, 41, 66)
_BLUE_RGB = (29, 78, 216)
_SLATE_DARK = (15, 23, 42)
_SLATE_MUTED = (71, 85, 105)
_BORDER_GRAY = (203, 213, 225)
_SURFACE_LIGHT = (248, 250, 252)
_NOTICE_BG = (241, 245, 249)

_STATUS_TRANSLATIONS: dict[LanguageCode, Mapping[str, str]] = {
    "en": {
        "DRAFT": "Draft",
        "SUBMITTED": "Submitted",
        "TRIAGE_PENDING": "Under Review",
        "NEEDS_CLARIFICATION": "Needs Clarification",
        "ASSIGNED": "Assigned",
        "IN_PROGRESS": "In Progress",
        "RESOLUTION_PENDING_REVIEW": "Resolution Pending Review",
        "RESOLVED": "Resolved",
        "REOPENED": "Reopened",
        "CLOSED": "Closed",
    },
    "hi": {
        "DRAFT": "प्रारूप",
        "SUBMITTED": "दर्ज",
        "TRIAGE_PENDING": "समीक्षाधीन",
        "NEEDS_CLARIFICATION": "स्पष्टीकरण आवश्यक",
        "ASSIGNED": "विभाग को आवंटित",
        "IN_PROGRESS": "प्रगति पर",
        "RESOLUTION_PENDING_REVIEW": "निराकरण समीक्षाधीन",
        "RESOLVED": "निराकृत",
        "REOPENED": "पुनः खोली गई",
        "CLOSED": "बंद",
    },
    "mr": {
        "DRAFT": "मसुदा",
        "SUBMITTED": "नोंदवली",
        "TRIAGE_PENDING": "तपासणीखाली",
        "NEEDS_CLARIFICATION": "स्पष्टीकरण आवश्यक",
        "ASSIGNED": "विभागाकडे सोपवली",
        "IN_PROGRESS": "काम सुरू आहे",
        "RESOLUTION_PENDING_REVIEW": "निवारण पुनरावलोकनाखाली",
        "RESOLVED": "निवारण झाले",
        "REOPENED": "पुन्हा उघडली",
        "CLOSED": "बंद",
    },
}

_RECEIPT_STRINGS: dict[LanguageCode, Mapping[str, str]] = {
    "en": {
        "portal_subtitle": "Citizen Grievance Portal",
        "title": "Grievance Submission Receipt",
        "tracking_ref": "Tracking Reference",
        "submitted_at": "Submission Date & Time",
        "status": "Submission Status",
        "citizen_details": "Citizen Details",
        "citizen_name": "Citizen Name",
        "registered_email": "Registered Email",
        "grievance_summary": "Grievance Summary & Routing",
        "complaint_title": "Complaint Title",
        "category": "Category",
        "subcategory": "Subcategory",
        "responsible_department": "Responsible Department",
        "location": "Taluka & Locality",
        "incident_date": "Incident Date",
        "incident_duration": "Duration / Ongoing Status",
        "reference_number": "Related Reference / Application No.",
        "desired_outcome": "Requested Resolution / Outcome",
        "description": "Original Complaint Description",
        "acknowledgement_heading": "Acknowledgement",
        "acknowledgement_body": (
            "Your grievance has been recorded on the LokSuno platform under tracking "
            "reference {ref}. Please retain this receipt for status tracking and "
            "follow-up on the portal."
        ),
        "disclaimer": (
            "This document acknowledges submission on the LokSuno platform. "
            "It is not a government-issued approval or resolution certificate."
        ),
        "not_provided": "Not provided",
        "generated_footer": (
            "Generated electronically from persisted LokSuno records · Page {page} of {total}"
        ),
    },
    "hi": {
        "portal_subtitle": "नागरिक शिकायत पोर्टल",
        "title": "शिकायत पंजीकरण रसीद",
        "tracking_ref": "संदर्भ संख्या (Tracking Ref)",
        "submitted_at": "दर्ज करने की तिथि और समय",
        "status": "वर्तमान स्थिति",
        "citizen_details": "नागरिक विवरण",
        "citizen_name": "नागरिक का नाम",
        "registered_email": "पंजीकृत ईमेल",
        "grievance_summary": "शिकायत सारांश और विभाग विवरण",
        "complaint_title": "शिकायत का शीर्षक",
        "category": "श्रेणी",
        "subcategory": "उप-श्रेणी",
        "responsible_department": "जिम्मेदार विभाग",
        "location": "तालुका और क्षेत्र",
        "incident_date": "घटना की तिथि",
        "incident_duration": "अवधि / स्थिति",
        "reference_number": "संबंधित संदर्भ / आवेदन संख्या",
        "desired_outcome": "अपेक्षित समाधान",
        "description": "मूल शिकायत विवरण",
        "acknowledgement_heading": "पावती सूचना",
        "acknowledgement_body": (
            "आपकी शिकायत संदर्भ संख्या {ref} के अंतर्गत LokSuno पोर्टल पर दर्ज कर ली गई है। "
            "कृपया स्थिति जांचने और आगे के संदर्भ के लिए यह रसीद सुरक्षित रखें।"
        ),
        "disclaimer": (
            "यह दस्तावेज़ LokSuno प्लेटफ़ॉर्म पर शिकायत दर्ज होने की पावती है। "
            "यह सरकार द्वारा जारी कोई स्वीकृति या समाधान प्रमाणपत्र नहीं है।"
        ),
        "not_provided": "उपलब्ध नहीं",
        "generated_footer": (
            "LokSuno में सहेजे गए रिकॉर्ड से इलेक्ट्रॉनिक रूप से निर्मित · पृष्ठ {page} / {total}"
        ),
    },
    "mr": {
        "portal_subtitle": "नागरिक तक्रार निवारण पोर्टल",
        "title": "तक्रार नोंदणी पावती",
        "tracking_ref": "संदर्भ क्रमांक (Tracking Ref)",
        "submitted_at": "नोंदणीची तारीख आणि वेळ",
        "status": "नोंदणी स्थिती",
        "citizen_details": "नागरिकाचा तपशील",
        "citizen_name": "नागरिकाचे नाव",
        "registered_email": "नोंदवलेला ईमेल",
        "grievance_summary": "तक्रार सारांश आणि विभाग तपशील",
        "complaint_title": "तक्रारीचे शीर्षक",
        "category": "वर्गवारी",
        "subcategory": "उप-वर्गवारी",
        "responsible_department": "जबाबदार विभाग",
        "location": "तालुका आणि परिसर",
        "incident_date": "घटनेची तारीख",
        "incident_duration": "कालावधी / स्थिती",
        "reference_number": "संबंधित संदर्भ / अर्ज क्रमांक",
        "desired_outcome": "अपेक्षित निवारण",
        "description": "मूळ तक्रारीचे वर्णन",
        "acknowledgement_heading": "पावती सूचना",
        "acknowledgement_body": (
            "तुमची तक्रार संदर्भ क्रमांक {ref} अंतर्गत LokSuno पोर्टलवर नोंदवली गेली आहे. "
            "कृपया पुढील स्थिती तपासण्यासाठी आणि पाठपुराव्यासाठी ही पावती जतन करा."
        ),
        "disclaimer": (
            "हा दस्तऐवज LokSuno प्लॅटफॉर्मवर तक्रार नोंदवल्याची पावती आहे. "
            "हे शासनाने दिलेले कोणतेही मंजुरी किंवा निवारण प्रमाणपत्र नाही."
        ),
        "not_provided": "उपलब्ध नाही",
        "generated_footer": "LokSuno मधील जतन केलेल्या नोंदीवरून संगणकीय निर्मित · पृष्ठ {page} / {total}",
    },
}

_DURATION_TRANSLATIONS: dict[LanguageCode, Mapping[str, str]] = {
    "en": {
        "today_new": "Started today",
        "days_1_7": "A few days (1–7 days)",
        "weeks_1_4": "1–4 weeks",
        "months_1_6": "1–6 months",
        "months_6_plus": "More than 6 months",
        "ongoing": "Ongoing / recurring",
        "unknown": "Unknown",
    },
    "hi": {
        "today_new": "आज शुरू हुआ",
        "days_1_7": "कुछ दिन (1–7 दिन)",
        "weeks_1_4": "1–4 सप्ताह",
        "months_1_6": "1–6 महीने",
        "months_6_plus": "6 महीने से अधिक",
        "ongoing": "जारी / बार-बार होने वाली समस्या",
        "unknown": "अज्ञात",
    },
    "mr": {
        "today_new": "आज सुरू झाले",
        "days_1_7": "काही दिवस (1–7 दिवस)",
        "weeks_1_4": "1–4 आठवडे",
        "months_1_6": "1–6 महिने",
        "months_6_plus": "6 महिन्यांपेक्षा जास्त",
        "ongoing": "सुरू असलेली / वारंवार घडणारी",
        "unknown": "माहीत नाही",
    },
}


def _translate_duration(language: LanguageCode, code: str) -> str:
    return _DURATION_TRANSLATIONS.get(language, _DURATION_TRANSLATIONS["en"]).get(
        code, sanitize_receipt_text(code)
    )


@dataclass(frozen=True)
class ReceiptFontBundle:
    """Resolved Unicode font paths for Latin and Devanagari rendering."""

    latin_regular: Path
    latin_bold: Path
    devanagari_regular: Path | None
    devanagari_bold: Path | None


def resolve_receipt_fonts() -> ReceiptFontBundle:
    """Resolve bundled Noto OFL TTF fonts with Nirmala fallback on Windows."""
    latin_reg = _ASSETS_FONTS_DIR / "NotoSans-Regular.ttf"
    latin_bold = _ASSETS_FONTS_DIR / "NotoSans-Bold.ttf"
    deva_reg = _ASSETS_FONTS_DIR / "NotoSansDevanagari-Regular.ttf"
    deva_bold = _ASSETS_FONTS_DIR / "NotoSansDevanagari-Bold.ttf"

    if latin_reg.is_file() and deva_reg.is_file():
        return ReceiptFontBundle(
            latin_regular=latin_reg,
            latin_bold=latin_bold if latin_bold.is_file() else latin_reg,
            devanagari_regular=deva_reg,
            devanagari_bold=deva_bold if deva_bold.is_file() else deva_reg,
        )

    if _WINDOWS_NIRMALA_TTC.is_file():
        return ReceiptFontBundle(
            latin_regular=_WINDOWS_NIRMALA_TTC,
            latin_bold=_WINDOWS_NIRMALA_TTC,
            devanagari_regular=None,
            devanagari_bold=None,
        )

    raise RuntimeError("No Unicode Devanagari-capable font files are available for PDF generation.")


def sanitize_receipt_text(raw: str | None, fallback: str = "") -> str:
    """Strip unsafe control characters while preserving Unicode text and line breaks."""
    if raw is None:
        return fallback
    normalized = raw.replace("\r\n", "\n").replace("\r", "\n")
    # Remove ASCII control bytes other than newline and tab
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", normalized).strip()
    return cleaned if cleaned else fallback


def safe_receipt_filename(tracking_ref: str) -> str:
    """Construct a safe Content-Disposition filename containing only ASCII safe chars."""
    cleaned_ref = re.sub(r"[^A-Za-z0-9_-]", "-", tracking_ref.strip()) or "grievance"
    return f"LokSuno-Receipt-{cleaned_ref}.pdf"


def _format_ist_timestamp(dt: datetime) -> str:
    if dt.tzinfo is None:
        aware = dt.replace(tzinfo=_IST)
    else:
        aware = dt.astimezone(_IST)
    return aware.strftime("%d %b %Y, %I:%M %p IST")


class _LokSunoReceiptPDF(FPDF):
    """FPDF document subclass providing consistent LokSuno header and footer."""

    def __init__(self, footer_template: str, portal_subtitle: str, font_family: str) -> None:
        super().__init__(orientation="P", unit="mm", format="A4")
        self._footer_template = footer_template
        self._portal_subtitle = portal_subtitle
        self._receipt_font = font_family
        self.alias_nb_pages()

    def header(self) -> None:
        if self.page_no() == 1:
            return
        prev_font = (self.font_family, self.font_style, self.font_size_pt)
        with self.local_context():
            self.set_font(self._receipt_font, "B", 10)
            self.set_text_color(*_NAVY_RGB)
            self.cell(0, 6, f"LokSuno — {self._portal_subtitle}", new_x="LMARGIN", new_y="NEXT")
            self.set_draw_color(*_BORDER_GRAY)
            self.line(15, self.get_y() + 1, 195, self.get_y() + 1)
        self.ln(4)
        if prev_font[0]:
            self.set_font(prev_font[0], prev_font[1], prev_font[2])
            if self.current_font is not None:
                # Re-emit outer page font state so wrapped multi_cell lines after q..Q keep Latin Tf
                self._out(f"BT /F{self.current_font.i} {self.font_size_pt:.2f} Tf ET")

    def footer(self) -> None:
        with self.local_context():
            self.set_y(-14)
            self.set_draw_color(*_BORDER_GRAY)
            self.line(15, self.get_y(), 195, self.get_y())
            self.set_y(-12)
            self.set_font(self._receipt_font, "", 8)
            self.set_text_color(*_SLATE_MUTED)
            text = self._footer_template.format(page=self.page_no(), total="{nb}")
            self.cell(0, 6, text, align="C")


def _write_key_value_row(
    pdf: _LokSunoReceiptPDF,
    font_family: str,
    label: str,
    value: str,
    label_width: float = 52.0,
) -> None:
    """Render a wrapped label/value pair with clean vertical alignment."""
    start_x = 15.0
    value_width = 180.0 - label_width

    if pdf.get_y() > 255:
        pdf.add_page()

    pdf.set_x(start_x)
    y_before = pdf.get_y()
    page_before = pdf.page_no()

    pdf.set_font(font_family, "B", 9.5)
    pdf.set_text_color(*_SLATE_MUTED)
    pdf.multi_cell(label_width, 5.5, label, border=0, align="L", wrapmode="WORD")
    y_after_label = pdf.get_y()
    page_after_label = pdf.page_no()

    pdf.page = page_before
    pdf.set_xy(start_x + label_width, y_before)
    pdf.set_font(font_family, "", 10)
    pdf.set_text_color(*_SLATE_DARK)
    pdf.multi_cell(value_width, 5.5, value, border=0, align="L", wrapmode="WORD")
    y_after_value = pdf.get_y()
    page_after_value = pdf.page_no()

    if page_after_value > page_after_label:
        next_y = y_after_value + 1.5
    elif page_after_label > page_after_value:
        pdf.page = page_after_label
        next_y = y_after_label + 1.5
    else:
        next_y = max(y_after_label, y_after_value) + 1.5

    pdf.set_draw_color(226, 232, 240)
    pdf.line(start_x, next_y, 195.0, next_y)
    pdf.set_y(next_y + 2.0)


def _normalize_language(raw_lang: str | None) -> LanguageCode:
    if raw_lang in ("en", "hi", "mr"):
        return raw_lang
    return "en"


def build_grievance_receipt_pdf(
    detail: GrievanceDetailResponse,
    profile: CitizenProfileResponse,
    language: str | None = None,
) -> bytes:
    """Render a citizen-only Unicode acknowledgement PDF receipt from persisted data."""
    lang = _normalize_language(language or profile.preferred_language)
    labels = _RECEIPT_STRINGS[lang]
    status_label = _STATUS_TRANSLATIONS[lang].get(detail.canonical_status, detail.status_label)
    fonts = resolve_receipt_fonts()

    pdf = _LokSunoReceiptPDF(
        footer_template=labels["generated_footer"],
        portal_subtitle=labels["portal_subtitle"],
        font_family="LokSunoBody",
    )
    pdf.set_margins(15, 14, 15)
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.set_title(f"{labels['title']} - {sanitize_receipt_text(detail.tracking_ref)}")
    pdf.set_author("LokSuno")
    pdf.set_creator("LokSuno Citizen Grievance Portal")

    pdf.add_font("LokSunoBody", "", str(fonts.latin_regular))
    pdf.add_font("LokSunoBody", "B", str(fonts.latin_bold))
    if fonts.devanagari_regular is not None and fonts.devanagari_bold is not None:
        pdf.add_font("NotoDeva", "", str(fonts.devanagari_regular))
        pdf.add_font("NotoDeva", "B", str(fonts.devanagari_bold))
        pdf.set_fallback_fonts(["NotoDeva"])

    try:
        pdf.set_text_shaping(use_shaping_engine=True)
    except Exception:
        # Proceed gracefully if shaping engine cannot initialize in a minimal runtime
        pass

    pdf.add_page()

    # Header band
    pdf.set_fill_color(*_NAVY_RGB)
    pdf.rect(15, 14, 180, 24, style="F")
    pdf.set_xy(20, 17.5)
    pdf.set_font("LokSunoBody", "B", 16)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(170, 7, "LokSuno", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(20)
    pdf.set_font("LokSunoBody", "", 10)
    pdf.set_text_color(219, 234, 254)
    pdf.cell(170, 6, labels["portal_subtitle"], new_x="LMARGIN", new_y="NEXT")

    pdf.set_y(43)
    pdf.set_font("LokSunoBody", "B", 15)
    pdf.set_text_color(*_SLATE_DARK)
    pdf.multi_cell(180, 7.5, labels["title"])
    pdf.ln(2)

    # Highlighted summary strip (Tracking Ref, Date/Time, Status)
    strip_top = pdf.get_y()
    pdf.set_fill_color(*_SURFACE_LIGHT)
    pdf.set_draw_color(*_BORDER_GRAY)
    pdf.rect(15, strip_top, 180, 19, style="DF")

    col_w = 58.0
    summary_cols = [
        (labels["tracking_ref"], sanitize_receipt_text(detail.tracking_ref)),
        (labels["submitted_at"], _format_ist_timestamp(detail.created_at)),
        (labels["status"], status_label),
    ]
    for idx, (col_lbl, col_val) in enumerate(summary_cols):
        x = 18.0 + idx * col_w
        pdf.set_xy(x, strip_top + 2.5)
        pdf.set_font("LokSunoBody", "", 8)
        pdf.set_text_color(*_SLATE_MUTED)
        pdf.cell(col_w - 2, 4.5, col_lbl)
        pdf.set_xy(x, strip_top + 8.5)
        pdf.set_font("LokSunoBody", "B", 9.5)
        pdf.set_text_color(*(_BLUE_RGB if idx == 0 else _SLATE_DARK))
        pdf.cell(col_w - 2, 6, col_val)

    pdf.set_y(strip_top + 24)

    # Citizen details section
    pdf.set_font("LokSunoBody", "B", 11)
    pdf.set_text_color(*_NAVY_RGB)
    pdf.cell(0, 6.5, labels["citizen_details"], new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(*_NAVY_RGB)
    pdf.line(15, pdf.get_y(), 195, pdf.get_y())
    pdf.ln(3)

    citizen_name = sanitize_receipt_text(profile.display_name, labels["not_provided"])
    citizen_email = sanitize_receipt_text(profile.email, labels["not_provided"])
    _write_key_value_row(pdf, "LokSunoBody", labels["citizen_name"], citizen_name)
    _write_key_value_row(pdf, "LokSunoBody", labels["registered_email"], citizen_email)
    pdf.ln(3)

    # Grievance metadata section
    pdf.set_font("LokSunoBody", "B", 11)
    pdf.set_text_color(*_NAVY_RGB)
    pdf.cell(0, 6.5, labels["grievance_summary"], new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(*_NAVY_RGB)
    pdf.line(15, pdf.get_y(), 195, pdf.get_y())
    pdf.ln(3)

    location_parts = [
        sanitize_receipt_text(detail.taluka_name),
        sanitize_receipt_text(detail.locality),
    ]
    location_text = ", ".join(part for part in location_parts if part) or labels["not_provided"]

    _write_key_value_row(
        pdf,
        "LokSunoBody",
        labels["complaint_title"],
        sanitize_receipt_text(detail.title, labels["not_provided"]),
    )
    _write_key_value_row(
        pdf,
        "LokSunoBody",
        labels["category"],
        sanitize_receipt_text(detail.category_name, labels["not_provided"]),
    )
    _write_key_value_row(
        pdf,
        "LokSunoBody",
        labels["subcategory"],
        sanitize_receipt_text(detail.subcategory, labels["not_provided"]),
    )
    _write_key_value_row(
        pdf,
        "LokSunoBody",
        labels["responsible_department"],
        sanitize_receipt_text(detail.department_name, labels["not_provided"]),
    )
    _write_key_value_row(
        pdf,
        "LokSunoBody",
        labels["location"],
        location_text,
    )
    if getattr(detail, "incident_date", None):
        _write_key_value_row(
            pdf,
            "LokSunoBody",
            labels["incident_date"],
            sanitize_receipt_text(str(detail.incident_date), labels["not_provided"]),
        )
    if getattr(detail, "incident_duration", None):
        _write_key_value_row(
            pdf,
            "LokSunoBody",
            labels["incident_duration"],
            _translate_duration(language, str(detail.incident_duration)),
        )
    if getattr(detail, "reference_number", None):
        _write_key_value_row(
            pdf,
            "LokSunoBody",
            labels["reference_number"],
            sanitize_receipt_text(detail.reference_number, labels["not_provided"]),
        )
    if getattr(detail, "desired_outcome", None):
        _write_key_value_row(
            pdf,
            "LokSunoBody",
            labels["desired_outcome"],
            sanitize_receipt_text(detail.desired_outcome, labels["not_provided"]),
        )
    pdf.ln(3)

    # Original description (multi-page capable, wraps long unbroken strings cleanly)
    pdf.set_font("LokSunoBody", "B", 11)
    pdf.set_text_color(*_NAVY_RGB)
    pdf.cell(0, 6.5, labels["description"], new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(*_NAVY_RGB)
    pdf.line(15, pdf.get_y(), 195, pdf.get_y())
    pdf.ln(3)

    description_text = sanitize_receipt_text(detail.description, labels["not_provided"])
    pdf.set_font("LokSunoBody", "", 10)
    if pdf.current_font is not None:
        pdf._out(f"BT /F{pdf.current_font.i} {pdf.font_size_pt:.2f} Tf ET")
    pdf.set_text_color(*_SLATE_DARK)
    # Break exceptionally long unbroken tokens safely so multi_cell never overflows page width
    safe_tokens: list[str] = []
    for token in description_text.split(" "):
        if len(token) > 75:
            safe_tokens.extend(token[i : i + 75] for i in range(0, len(token), 75))
        else:
            safe_tokens.append(token)
    wrapped_description = " ".join(safe_tokens)
    pdf.multi_cell(180, 5.8, wrapped_description, align="L", wrapmode="WORD")
    pdf.ln(5)

    # Acknowledgement & Mandatory Legal Notice Block
    if pdf.get_y() > 240:
        pdf.add_page()

    ack_text = labels["acknowledgement_body"].format(ref=sanitize_receipt_text(detail.tracking_ref))
    disclaimer_text = labels["disclaimer"]

    box_y = pdf.get_y()
    pdf.set_fill_color(*_NOTICE_BG)
    pdf.set_draw_color(*_NAVY_RGB)
    # Compute approximate height cleanly by drawing border box around written block
    pdf.set_xy(19, box_y + 3)
    pdf.set_font("LokSunoBody", "B", 10)
    pdf.set_text_color(*_NAVY_RGB)
    pdf.cell(172, 5.5, labels["acknowledgement_heading"], new_x="LMARGIN", new_y="NEXT")

    pdf.set_x(19)
    pdf.set_font("LokSunoBody", "", 9.5)
    pdf.set_text_color(*_SLATE_DARK)
    pdf.multi_cell(172, 5.2, ack_text, align="L")
    pdf.ln(2)

    pdf.set_x(19)
    pdf.set_font("LokSunoBody", "B", 9.5)
    pdf.set_text_color(*_NAVY_RGB)
    pdf.multi_cell(172, 5.2, disclaimer_text, align="L")
    box_end = pdf.get_y() + 3

    pdf.set_draw_color(*_NAVY_RGB)
    pdf.rect(15, box_y, 180, box_end - box_y, style="D")
    pdf.set_y(box_end + 2)

    return bytes(pdf.output())
