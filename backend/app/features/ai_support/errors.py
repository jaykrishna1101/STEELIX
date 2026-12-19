"""Structured error taxonomy and safe multilingual fallbacks (A00/A01)."""

from __future__ import annotations

from enum import StrEnum

from fastapi import status

from app.features.ai_support.schemas import SuggestedAction, SupportErrorEnvelope


class SupportErrorCode(StrEnum):
    """Deterministic A00/A01 error codes."""

    AUTH_REQUIRED = "AUTH_REQUIRED"
    SESSION_NOT_FOUND = "SESSION_NOT_FOUND"
    SESSION_FORBIDDEN = "SESSION_FORBIDDEN"
    SESSION_EXPIRED = "SESSION_EXPIRED"
    UNEXPECTED_AUTH_PARAMETER = "UNEXPECTED_AUTH_PARAMETER"
    INVALID_NAVIGATION_TOPIC = "INVALID_NAVIGATION_TOPIC"
    CONSENT_REQUIRED = "CONSENT_REQUIRED"
    TOOL_UNAVAILABLE = "TOOL_UNAVAILABLE"
    TOOL_VALIDATION_FAILED = "TOOL_VALIDATION_FAILED"
    TOOL_TIMEOUT = "TOOL_TIMEOUT"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    PROVIDER_TIMEOUT = "PROVIDER_TIMEOUT"
    INVALID_PROVIDER_RESPONSE = "INVALID_PROVIDER_RESPONSE"
    RATE_LIMITED = "RATE_LIMITED"
    INVALID_MESSAGE = "INVALID_MESSAGE"
    DB_UNAVAILABLE = "DB_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


_ERROR_HTTP_MAP: dict[SupportErrorCode, int] = {
    SupportErrorCode.AUTH_REQUIRED: status.HTTP_401_UNAUTHORIZED,
    SupportErrorCode.SESSION_NOT_FOUND: status.HTTP_404_NOT_FOUND,
    SupportErrorCode.SESSION_FORBIDDEN: status.HTTP_404_NOT_FOUND,
    SupportErrorCode.SESSION_EXPIRED: status.HTTP_410_GONE,
    SupportErrorCode.UNEXPECTED_AUTH_PARAMETER: status.HTTP_400_BAD_REQUEST,
    SupportErrorCode.INVALID_NAVIGATION_TOPIC: status.HTTP_422_UNPROCESSABLE_ENTITY,
    SupportErrorCode.CONSENT_REQUIRED: status.HTTP_400_BAD_REQUEST,
    SupportErrorCode.TOOL_UNAVAILABLE: status.HTTP_200_OK,
    SupportErrorCode.TOOL_VALIDATION_FAILED: status.HTTP_422_UNPROCESSABLE_ENTITY,
    SupportErrorCode.TOOL_TIMEOUT: status.HTTP_504_GATEWAY_TIMEOUT,
    SupportErrorCode.PROVIDER_UNAVAILABLE: status.HTTP_503_SERVICE_UNAVAILABLE,
    SupportErrorCode.PROVIDER_TIMEOUT: status.HTTP_504_GATEWAY_TIMEOUT,
    SupportErrorCode.INVALID_PROVIDER_RESPONSE: status.HTTP_502_BAD_GATEWAY,
    SupportErrorCode.RATE_LIMITED: status.HTTP_429_TOO_MANY_REQUESTS,
    SupportErrorCode.INVALID_MESSAGE: status.HTTP_422_UNPROCESSABLE_ENTITY,
    SupportErrorCode.DB_UNAVAILABLE: status.HTTP_503_SERVICE_UNAVAILABLE,
    SupportErrorCode.INTERNAL_ERROR: status.HTTP_500_INTERNAL_SERVER_ERROR,
}

_LOCALIZED_MESSAGES: dict[str, dict[SupportErrorCode, str]] = {
    "en": {
        SupportErrorCode.AUTH_REQUIRED: (
            "Please sign in to access personal grievance information, or use Public Track "
            "with your reference number."
        ),
        SupportErrorCode.SESSION_NOT_FOUND: (
            "This support session was not found. You can start a new support conversation."
        ),
        SupportErrorCode.SESSION_FORBIDDEN: (
            "This support session was not found. You can start a new support conversation."
        ),
        SupportErrorCode.SESSION_EXPIRED: (
            "Your support session has expired due to inactivity. Start a new session to continue."
        ),
        SupportErrorCode.RATE_LIMITED: (
            "Too many support requests in a short period. Please wait a moment and try again."
        ),
        SupportErrorCode.PROVIDER_UNAVAILABLE: (
            "LokSuno Support AI is currently unavailable. You can still submit or track "
            "grievances directly using the standard portal pages."
        ),
        SupportErrorCode.PROVIDER_TIMEOUT: (
            "The support assistant took too long to respond. Please retry or use the standard "
            "LokSuno pages below."
        ),
        SupportErrorCode.INVALID_PROVIDER_RESPONSE: (
            "We could not process the assistant response safely. Please retry or use the "
            "standard LokSuno pages."
        ),
        SupportErrorCode.TOOL_UNAVAILABLE: (
            "That lookup capability is not yet connected in this environment. You can use the "
            "standard LokSuno pages below."
        ),
        SupportErrorCode.INVALID_MESSAGE: (
            "Please enter a valid message between 1 and 4,000 characters."
        ),
        SupportErrorCode.DB_UNAVAILABLE: (
            "Support storage is temporarily unavailable. Please retry or use the standard portal."
        ),
        SupportErrorCode.INTERNAL_ERROR: (
            "An unexpected error occurred while processing your support request. Standard "
            "LokSuno grievance filing and tracking remain available."
        ),
    },
    "hi": {
        SupportErrorCode.PROVIDER_UNAVAILABLE: (
            "LokSuno सहायता AI अभी उपलब्ध नहीं है। आप मानक पोर्टल पृष्ठों से अपनी शिकायत "
            "दर्ज या ट्रैक कर सकते हैं।"
        ),
        SupportErrorCode.AUTH_REQUIRED: (
            "अपनी व्यक्तिगत शिकायत की जानकारी देखने के लिए कृपया साइन इन करें, या संदर्भ "
            "संख्या से पब्लिक ट्रैक का उपयोग करें।"
        ),
        SupportErrorCode.SESSION_EXPIRED: (
            "निष्क्रियता के कारण आपका सहायता सत्र समाप्त हो गया है। जारी रखने के लिए नया सत्र शुरू करें।"
        ),
    },
    "mr": {
        SupportErrorCode.PROVIDER_UNAVAILABLE: (
            "LokSuno सहाय्य AI सध्या उपलब्ध नाही. तुम्ही नेहमीच्या पोर्टल पृष्ठांवरून "
            "तक्रार नोंदवू किंवा तपासू शकता."
        ),
        SupportErrorCode.AUTH_REQUIRED: (
            "तुमच्या वैयक्तिक तक्रारीची माहिती पाहण्यासाठी कृपया साइन इन करा, किंवा संदर्भ "
            "क्रमांकासह पब्लिक ट्रॅक वापरा."
        ),
        SupportErrorCode.SESSION_EXPIRED: (
            "निष्क्रियतेमुळे तुमचे सहाय्य सत्र कालबाह्य झाले आहे. सुरू ठेवण्यासाठी नवीन सत्र सुरू करा."
        ),
    },
}

DEFAULT_SAFE_FALLBACK_ACTIONS: list[SuggestedAction] = [
    SuggestedAction(
        topic_id="submit_grievance",
        label="Open Standard Grievance Form",
        route="/portal?view=new_grievance",
    ),
    SuggestedAction(
        topic_id="public_track",
        label="Track a Grievance",
        route="/track",
    ),
    SuggestedAction(
        topic_id="help_faq",
        label="Help & FAQ",
        route="/help",
    ),
]


class SupportRuntimeError(Exception):
    """Domain exception carrying a safe A00 error code and HTTP status."""

    def __init__(
        self,
        code: SupportErrorCode,
        detail: str | None = None,
        *,
        retryable: bool = False,
        locale: str = "en",
    ) -> None:
        self.code = code
        self.http_status = _ERROR_HTTP_MAP.get(code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.retryable = retryable
        self.locale = locale if locale in {"en", "hi", "mr"} else "en"
        self.user_message = detail or get_localized_error_message(code, self.locale)
        super().__init__(self.user_message)


def get_localized_error_message(code: SupportErrorCode, locale: str = "en") -> str:
    """Return a safe, citizen-readable fallback message for the given error code."""
    lang = locale if locale in {"en", "hi", "mr"} else "en"
    lang_map = _LOCALIZED_MESSAGES.get(lang, {})
    if code in lang_map:
        return lang_map[code]
    return _LOCALIZED_MESSAGES["en"].get(
        code,
        "Unable to complete your support request right now. "
        "Standard LokSuno pages remain available.",
    )


def build_safe_error_envelope(
    code: SupportErrorCode,
    *,
    trace_id: str,
    locale: str = "en",
    retryable: bool = False,
    user_message: str | None = None,
) -> SupportErrorEnvelope:
    """Construct a safe A00 error envelope with no stack traces or internal secrets."""
    return SupportErrorEnvelope(
        error_code=code.value,
        http_status=_ERROR_HTTP_MAP.get(code, status.HTTP_500_INTERNAL_SERVER_ERROR),
        retryable=retryable,
        user_message=user_message or get_localized_error_message(code, locale),
        fallback_actions=list(DEFAULT_SAFE_FALLBACK_ACTIONS),
        trace_id=trace_id,
    )
