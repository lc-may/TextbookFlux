"""Backward-compatible imports for the Qwen TTS provider."""

from __future__ import annotations

from pathlib import Path

from .providers.base import SynthesisRequest
from .providers.qwen import (
    QwenConversationProvider,
    QwenSynthesizerOptions as SynthesizerOptions,
    QwenTTSError,
)


class QwenTTSSynthesizer(QwenConversationProvider):
    def synthesize_to_wav(
        self,
        text: str | SynthesisRequest,
        voice: str | Path,
        output_file: Path | None = None,
    ) -> str:
        if isinstance(text, SynthesisRequest):
            return super().synthesize_to_wav(text, voice)  # type: ignore[arg-type]
        if output_file is None or not isinstance(voice, str):
            raise TypeError("Expected synthesize_to_wav(text, voice, output_file).")
        request = SynthesisRequest(
            text=text,
            voice_ref=voice,
            style_instruction=self.options.instructions,
            synthesis_language=self.options.language_type,
        )
        return super().synthesize_to_wav(request, output_file)


__all__ = ["QwenTTSError", "QwenTTSSynthesizer", "SynthesizerOptions"]
