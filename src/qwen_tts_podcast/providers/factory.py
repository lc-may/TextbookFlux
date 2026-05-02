"""Build concrete TTS providers from normalized settings."""

from __future__ import annotations

from qwen_tts_podcast.config import TTSSettings

from .base import TTSEngine
from .cosyvoice import CosyVoiceOptions, CosyVoiceRestProvider
from .qwen import QwenConversationProvider, QwenSynthesizerOptions


def build_tts_engine(settings: TTSSettings) -> TTSEngine:
    if settings.engine == "qwen":
        return QwenConversationProvider(
            QwenSynthesizerOptions(
                api_key=settings.api_key,
                base_url=settings.base_url,
                model=settings.model,
                language_type=settings.language_type,
                instructions=settings.instructions,
                optimize_instructions=settings.optimize_instructions,
                max_retries=settings.tts_max_retries,
                request_timeout=settings.tts_timeout_seconds,
            )
        )
    if settings.engine == "cosyvoice":
        return CosyVoiceRestProvider(
            CosyVoiceOptions(
                api_key=settings.api_key,
                base_url=settings.base_url,
                model=settings.model,
                sample_rate=settings.sample_rate,
                instruction=settings.instructions,
                max_retries=settings.tts_max_retries,
                request_timeout=settings.tts_timeout_seconds,
            )
        )
    raise ValueError(f"Unsupported TTS engine: {settings.engine}")
