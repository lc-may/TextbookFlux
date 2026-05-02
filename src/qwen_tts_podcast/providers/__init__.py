"""TTS provider abstractions and factory helpers."""

from .base import SynthesisRequest, TTSEngine, TTSError
from .factory import build_tts_engine

__all__ = ["SynthesisRequest", "TTSEngine", "TTSError", "build_tts_engine"]
