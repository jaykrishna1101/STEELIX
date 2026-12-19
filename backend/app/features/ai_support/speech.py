"""ElevenLabs server-side STT/TTS integration and push-to-talk voice contracts (A04)."""

from __future__ import annotations

import asyncio
import base64
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal, Protocol

import httpx
from dotenv import dotenv_values
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.features.ai_support.errors import SupportErrorCode, SupportRuntimeError
from app.features.ai_support.language import detect_utterance_language
from app.features.ai_support.schemas import (
    DynamicGuideAction,
    GrievanceDraftProgressState,
    GuidanceSessionState,
    PrefilledGrievanceDraft,
    StrictSupportModel,
    SuggestedAction,
    SupportedLocale,
)

_REPO_ROOT = Path(__file__).resolve().parents[4]
_ALLOWED_AUDIO_MIMES = frozenset(
    {
        "audio/webm",
        "audio/wav",
        "audio/x-wav",
        "audio/mpeg",
        "audio/mp3",
        "audio/ogg",
        "audio/mp4",
    }
)


def _read_shared_speech_env() -> dict[str, str]:
    merged: dict[str, str] = {}
    for env_path in (_REPO_ROOT / ".env", Path(".env")):
        if env_path.exists():
            for k, v in dotenv_values(env_path).items():
                if v is not None and v.strip():
                    merged[k] = v.strip()
    for key in ("SPEECH_PROVIDER", "SPEECH_API_KEY"):
        val = os.environ.get(key)
        if val is not None and val.strip():
            merged[key] = val.strip()
    return merged


class AiSpeechSettings(BaseSettings):
    """Server-side ElevenLabs speech configuration (never exposed to clients)."""

    model_config = SettingsConfigDict(
        env_prefix="LOKSUNO_AI_SPEECH_",
        env_file=(_REPO_ROOT / ".env", Path(".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    provider: Literal["unconfigured", "elevenlabs", "fake"] = "unconfigured"
    api_key: str | None = Field(default=None, repr=False)
    stt_model_id: str = "scribe_v2"
    tts_model_id: str = "eleven_v3"
    default_voice_id: str = ""
    base_url: str = "https://api.elevenlabs.io/v1"
    timeout_seconds: float = Field(default=30.0, gt=0.5, le=90.0)
    max_audio_bytes: int = Field(default=10 * 1024 * 1024, ge=1024, le=25 * 1024 * 1024)
    min_stt_confidence: float = Field(default=0.65, ge=0.0, le=1.0)
    allow_personal_audio_to_cloud_speech: bool = False

    @model_validator(mode="after")
    def _apply_shared_speech_defaults(self) -> AiSpeechSettings:
        shared = _read_shared_speech_env()
        if (
            self.provider == "unconfigured"
            and shared.get("SPEECH_PROVIDER", "").lower() == "elevenlabs"
        ):
            self.provider = "elevenlabs"
        if not self.api_key and shared.get("SPEECH_API_KEY"):
            self.api_key = shared["SPEECH_API_KEY"]
        return self

    @property
    def is_live_ready(self) -> bool:
        return self.provider == "elevenlabs" and bool(self.api_key)


@lru_cache(maxsize=1)
def get_ai_speech_settings() -> AiSpeechSettings:
    return AiSpeechSettings()


@dataclass(frozen=True)
class TranscriptionResult:
    transcript: str
    detected_language: SupportedLocale
    confidence: float
    needs_confirmation: bool
    provider_used: str


@dataclass(frozen=True)
class SynthesisResult:
    audio_bytes: bytes
    content_type: str
    provider_used: str


class SupportSpeechProvider(Protocol):
    async def transcribe(
        self,
        audio_bytes: bytes,
        *,
        mime_type: str,
        preferred_language: SupportedLocale = "en",
    ) -> TranscriptionResult: ...

    async def synthesize(
        self,
        text: str,
        *,
        language: SupportedLocale = "en",
    ) -> SynthesisResult: ...


def validate_audio_upload(
    audio_bytes: bytes,
    mime_type: str,
    *,
    max_audio_bytes: int = 10 * 1024 * 1024,
    locale: SupportedLocale = "en",
) -> None:
    """Validate audio payload size and MIME type before calling speech provider."""
    if not audio_bytes:
        raise SupportRuntimeError(
            SupportErrorCode.TOOL_VALIDATION_FAILED,
            "Audio recording is empty.",
            locale=locale,
        )
    if len(audio_bytes) > max_audio_bytes:
        raise SupportRuntimeError(
            SupportErrorCode.TOOL_VALIDATION_FAILED,
            "Audio recording exceeds maximum allowed size.",
            locale=locale,
        )
    clean_mime = mime_type.split(";")[0].strip().lower()
    if clean_mime not in _ALLOWED_AUDIO_MIMES:
        raise SupportRuntimeError(
            SupportErrorCode.TOOL_VALIDATION_FAILED,
            f"Unsupported audio format: {clean_mime}",
            locale=locale,
        )


class UnconfiguredSpeechProvider:
    """Honest provider when ElevenLabs credentials are not configured."""

    async def transcribe(
        self,
        audio_bytes: bytes,
        *,
        mime_type: str,
        preferred_language: SupportedLocale = "en",
    ) -> TranscriptionResult:
        raise SupportRuntimeError(
            SupportErrorCode.PROVIDER_UNAVAILABLE,
            "Live voice transcription is pending ElevenLabs activation. "
            "Text chat remains available.",
            retryable=False,
            locale=preferred_language,
        )

    async def synthesize(
        self,
        text: str,
        *,
        language: SupportedLocale = "en",
    ) -> SynthesisResult:
        raise SupportRuntimeError(
            SupportErrorCode.PROVIDER_UNAVAILABLE,
            "Live voice synthesis is pending ElevenLabs activation. Text chat remains available.",
            retryable=False,
            locale=language,
        )


_NON_SPEECH_ANNOTATION_RE = re.compile(r"\[[^\]]*\]|\([^)]*\)")


def _clean_stt_transcript(raw_text: str) -> str:
    """Strip non-speech STT annotations like [laughs] or [music] cleanly."""
    cleaned = _NON_SPEECH_ANNOTATION_RE.sub(" ", raw_text or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) < 2 or not re.search(r"[\w\u0900-\u097F]{2,}", cleaned):
        return ""
    return cleaned


class ElevenLabsSpeechProvider:
    """Server-side ElevenLabs STT (scribe_v3) and TTS (eleven_v3) adapter."""

    def __init__(self, settings: AiSpeechSettings) -> None:
        self._settings = settings
        self._pinned_voice: tuple[str, str] | None = None

    async def transcribe(
        self,
        audio_bytes: bytes,
        *,
        mime_type: str,
        preferred_language: SupportedLocale = "en",
    ) -> TranscriptionResult:
        if not self._settings.api_key:
            raise SupportRuntimeError(
                SupportErrorCode.PROVIDER_UNAVAILABLE,
                "ElevenLabs API key is not configured.",
                locale=preferred_language,
            )
        validate_audio_upload(
            audio_bytes,
            mime_type,
            max_audio_bytes=self._settings.max_audio_bytes,
            locale=preferred_language,
        )
        url = f"{self._settings.base_url.rstrip('/')}/speech-to-text"
        headers = {"xi-api-key": self._settings.api_key}
        ext = "wav" if "wav" in mime_type.lower() else "webm"
        files = {"file": (f"recording.{ext}", audio_bytes, mime_type)}
        model_candidates = [self._settings.stt_model_id]
        if self._settings.stt_model_id != "scribe_v2":
            model_candidates.append("scribe_v2")

        resp: httpx.Response | None = None
        for model_id in model_candidates:
            data = {"model_id": model_id}
            for attempt in range(2):
                try:
                    async with httpx.AsyncClient(timeout=self._settings.timeout_seconds) as client:
                        resp = await client.post(url, headers=headers, data=data, files=files)
                except httpx.TimeoutException as exc:
                    if attempt == 0:
                        await asyncio.sleep(0.5)
                        continue
                    raise SupportRuntimeError(
                        SupportErrorCode.PROVIDER_TIMEOUT,
                        detail="Voice transcription timed out due to network latency.",
                        retryable=True,
                        locale=preferred_language,
                    ) from exc
                except httpx.HTTPError as exc:
                    if attempt == 0:
                        await asyncio.sleep(0.5)
                        continue
                    raise SupportRuntimeError(
                        SupportErrorCode.PROVIDER_UNAVAILABLE,
                        detail="Unable to reach voice transcription service.",
                        retryable=True,
                        locale=preferred_language,
                    ) from exc
                if resp.status_code in {429, 502, 503, 504} and attempt == 0:
                    await asyncio.sleep(0.6)
                    continue
                break
            if resp is not None and (
                resp.status_code == 200 or resp.status_code not in {400, 404, 422}
            ):
                break

        if resp is None or resp.status_code != 200:
            status_code = resp.status_code if resp is not None else 503
            raise SupportRuntimeError(
                SupportErrorCode.PROVIDER_UNAVAILABLE,
                detail=f"Voice transcription returned HTTP {status_code}.",
                retryable=status_code >= 500 or status_code == 429,
                locale=preferred_language,
            )

        body = resp.json()
        raw_transcript = str(body.get("text") or "").strip()
        transcript = _clean_stt_transcript(raw_transcript)
        if not transcript:
            return TranscriptionResult(
                transcript="",
                detected_language=preferred_language,
                confidence=0.0,
                needs_confirmation=False,
                provider_used="elevenlabs",
            )
        raw_prob = body.get("language_probability")
        confidence = float(raw_prob) if raw_prob is not None else 0.9
        raw_lang = str(body.get("language_code") or "").lower()[:2]
        detected: SupportedLocale = (
            raw_lang  # type: ignore[assignment]
            if raw_lang in {"en", "hi", "mr"}
            else detect_utterance_language(transcript, fallback=preferred_language)
        )
        # ElevenLabs returns language_probability (language ID certainty), not word accuracy.
        # Only pause for confirmation when the transcript is empty, single-word low-confidence,
        # or extremely low language certainty (< 0.15).
        word_count = len(transcript.split())
        if not transcript:
            needs_confirm = True
        elif word_count >= 2:
            needs_confirm = confidence < 0.15
        else:
            needs_confirm = confidence < self._settings.min_stt_confidence
        return TranscriptionResult(
            transcript=transcript,
            detected_language=detected,
            confidence=confidence,
            needs_confirmation=needs_confirm,
            provider_used="elevenlabs",
        )

    async def synthesize(
        self,
        text: str,
        *,
        language: SupportedLocale = "en",
    ) -> SynthesisResult:
        if not self._settings.api_key or not self._settings.default_voice_id:
            raise SupportRuntimeError(
                SupportErrorCode.PROVIDER_UNAVAILABLE,
                "ElevenLabs API key or default voice ID is not configured.",
                locale=language,
            )
        headers = {
            "xi-api-key": self._settings.api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        }
        if self._pinned_voice is not None:
            attempts: list[tuple[str, str]] = [self._pinned_voice]
        else:
            attempts = [(self._settings.default_voice_id, self._settings.tts_model_id)]
            # Free-tier ElevenLabs accounts reject community library voices (HTTP 402);
            # fall back to verified premade voice (Sarah) + eleven_multilingual_v2 and pin it
            # so subsequent turns never alternate male/female voices.
            if self._settings.default_voice_id != "EXAVITQu4vr4xnSDxMaL":
                attempts.append(("EXAVITQu4vr4xnSDxMaL", "eleven_multilingual_v2"))

        resp: httpx.Response | None = None
        used_pair: tuple[str, str] | None = None
        for voice_id, model_id in attempts:
            url = f"{self._settings.base_url.rstrip('/')}/text-to-speech/{voice_id}"
            payload = {"text": text[:2000], "model_id": model_id}
            for attempt in range(2):
                try:
                    async with httpx.AsyncClient(timeout=self._settings.timeout_seconds) as client:
                        resp = await client.post(url, headers=headers, json=payload)
                except httpx.TimeoutException as exc:
                    if attempt == 0:
                        await asyncio.sleep(0.5)
                        continue
                    raise SupportRuntimeError(
                        SupportErrorCode.PROVIDER_TIMEOUT,
                        detail="Voice synthesis timed out due to network latency.",
                        retryable=True,
                        locale=language,
                    ) from exc
                except httpx.HTTPError as exc:
                    if attempt == 0:
                        await asyncio.sleep(0.5)
                        continue
                    raise SupportRuntimeError(
                        SupportErrorCode.PROVIDER_UNAVAILABLE,
                        detail="Unable to reach voice synthesis service.",
                        retryable=True,
                        locale=language,
                    ) from exc
                if resp.status_code in {429, 502, 503, 504} and attempt == 0:
                    await asyncio.sleep(0.6)
                    continue
                break
            if resp is not None and resp.status_code == 200 and resp.content:
                used_pair = (voice_id, model_id)
                break
            if resp is not None and resp.status_code not in {400, 402, 404, 422}:
                break

        if used_pair is not None:
            self._pinned_voice = used_pair

        if resp is None or resp.status_code != 200 or not resp.content:
            status_code = resp.status_code if resp is not None else 503
            raise SupportRuntimeError(
                SupportErrorCode.PROVIDER_UNAVAILABLE,
                detail=f"Voice synthesis returned HTTP {status_code}.",
                retryable=status_code >= 500 or status_code == 429,
                locale=language,
            )
        return SynthesisResult(
            audio_bytes=resp.content,
            content_type="audio/mpeg",
            provider_used="elevenlabs",
        )


class FakeSpeechProvider:
    """Deterministic speech test double."""

    def __init__(
        self,
        *,
        transcript: str = "How do I submit a grievance?",
        detected_language: SupportedLocale = "en",
        confidence: float = 0.95,
        raise_error: SupportRuntimeError | None = None,
    ) -> None:
        self.transcript = transcript
        self.detected_language = detected_language
        self.confidence = confidence
        self.raise_error = raise_error

    async def transcribe(
        self,
        audio_bytes: bytes,
        *,
        mime_type: str,
        preferred_language: SupportedLocale = "en",
    ) -> TranscriptionResult:
        validate_audio_upload(audio_bytes, mime_type, locale=preferred_language)
        if self.raise_error is not None:
            raise self.raise_error
        return TranscriptionResult(
            transcript=self.transcript,
            detected_language=self.detected_language,
            confidence=self.confidence,
            needs_confirmation=self.confidence < 0.65,
            provider_used="fake",
        )

    async def synthesize(
        self,
        text: str,
        *,
        language: SupportedLocale = "en",
    ) -> SynthesisResult:
        if self.raise_error is not None:
            raise self.raise_error
        return SynthesisResult(
            audio_bytes=b"ID3FAKEAUDIO",
            content_type="audio/mpeg",
            provider_used="fake",
        )


def create_speech_provider(settings: AiSpeechSettings) -> SupportSpeechProvider:
    if settings.provider == "elevenlabs" and settings.api_key:
        return ElevenLabsSpeechProvider(settings)
    if settings.provider == "fake":
        return FakeSpeechProvider()
    return UnconfiguredSpeechProvider()


class VoiceTranscriptionResponse(StrictSupportModel):
    transcript: str
    detected_language: SupportedLocale
    confidence: float
    needs_confirmation: bool
    speech_status: Literal["transcribed", "pending_activation", "failed"]


class VoiceTurnResponse(StrictSupportModel):
    transcript: str
    detected_language: SupportedLocale
    needs_confirmation: bool
    assistant_reply: str
    intent: str
    audio_base64: str | None = None
    audio_content_type: str | None = None
    tts_status: Literal["synthesized", "pending_activation", "skipped_privacy", "failed"]
    suggested_actions: list[SuggestedAction] = Field(default_factory=list)
    dynamic_guide_action: DynamicGuideAction | None = None
    guidance_state: GuidanceSessionState | None = None
    grievance_draft: PrefilledGrievanceDraft | None = None
    draft_state: GrievanceDraftProgressState | None = None
    client_action: Literal[
        "none", "request_live_location", "prompt_evidence_upload", "prefill_grievance_form"
    ] = "none"


def encode_audio_base64(audio_bytes: bytes) -> str:
    return base64.b64encode(audio_bytes).decode("ascii")
