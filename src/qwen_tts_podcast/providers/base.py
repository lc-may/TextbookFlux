"""Provider-neutral TTS request types."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


class TTSError(RuntimeError):
    """Raised when synthesis fails."""


@dataclass(frozen=True)
class SynthesisRequest:
    text: str
    voice_ref: str
    style_instruction: str | None = None
    synthesis_language: str | None = None
    output_format: str = "wav"
    sample_rate: int = 24000


class TTSEngine(Protocol):
    def synthesize_to_wav(self, request: SynthesisRequest, output_file: Path) -> str | None:
        """Synthesize request text into a readable PCM WAV file."""
