"""REST provider for CosyVoice non-streaming synthesis."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from http import HTTPStatus
import logging
from pathlib import Path
import time
from typing import Any
import wave

from .base import SynthesisRequest, TTSError


LOGGER = logging.getLogger(__name__)
SPEECH_SYNTHESIZER_PATH = "/services/audio/tts/SpeechSynthesizer"


@dataclass(frozen=True)
class CosyVoiceOptions:
    api_key: str
    base_url: str
    model: str
    sample_rate: int = 24000
    instruction: str | None = None
    request_timeout: float = 60.0
    max_retries: int = 3


class CosyVoiceError(TTSError):
    """Raised when CosyVoice synthesis fails."""


class CosyVoiceRestProvider:
    def __init__(self, options: CosyVoiceOptions) -> None:
        if not options.api_key:
            raise CosyVoiceError("Missing DASHSCOPE_API_KEY in .tts_podcast or environment.")
        self.options = options

    def synthesize_to_wav(self, request: SynthesisRequest, output_file: Path) -> str | None:
        payload = self._build_payload(request)
        response_payload = self._post_with_retries(payload)
        audio = _get_value(_get_value(response_payload, "output"), "audio")
        audio_url = _get_value(audio, "url")
        audio_data = _get_value(audio, "data")
        if audio_url:
            self._download(str(audio_url), output_file)
            return str(audio_url)
        if audio_data:
            self._write_audio_data(audio_data, output_file)
            return None
        raise CosyVoiceError(f"CosyVoice response did not include audio: {self._safe_response(response_payload)}")

    def _build_payload(self, request: SynthesisRequest) -> dict[str, Any]:
        if request.output_format != "wav":
            raise CosyVoiceError("CosyVoice provider only supports WAV segment output.")
        input_payload: dict[str, Any] = {
            "text": request.text,
            "voice": request.voice_ref,
            "format": "wav",
            "sample_rate": request.sample_rate or self.options.sample_rate,
        }
        instruction = (
            request.style_instruction if request.style_instruction is not None else self.options.instruction
        )
        if instruction:
            input_payload["instruction"] = instruction
        return {
            "model": self.options.model,
            "input": input_payload,
        }

    def _post_with_retries(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            import requests
        except ImportError as exc:
            raise CosyVoiceError("Missing dependency: requests. Run python3 -m pip install -e .") from exc

        max_retries = max(0, self.options.max_retries)
        max_attempts = max_retries + 1
        last_error: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                response = requests.post(
                    self._endpoint_url(),
                    headers={
                        "Authorization": f"Bearer {self.options.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                    timeout=self.options.request_timeout,
                )
                if self._is_retryable_status(response.status_code) and attempt < max_attempts:
                    self._log_retry(attempt, max_attempts, CosyVoiceError(response.text[:500]))
                    continue
                if response.status_code != HTTPStatus.OK:
                    raise CosyVoiceError(
                        f"CosyVoice request failed: status={response.status_code}, body={response.text[:1000]}"
                    )
                return response.json()
            except Exception as exc:
                if isinstance(exc, CosyVoiceError):
                    raise
                if self._is_retryable_exception(exc) and attempt < max_attempts:
                    last_error = exc
                    self._log_retry(attempt, max_attempts, exc)
                    continue
                raise CosyVoiceError(f"CosyVoice request failed: {exc}") from exc
        raise CosyVoiceError(f"CosyVoice request failed after retries: {last_error}")

    def _download(self, audio_url: str, output_file: Path) -> None:
        try:
            import requests
        except ImportError as exc:
            raise CosyVoiceError("Missing dependency: requests. Run python3 -m pip install -e .") from exc

        output_file.parent.mkdir(parents=True, exist_ok=True)
        partial_file = output_file.with_name(f"{output_file.name}.part")
        if partial_file.exists():
            partial_file.unlink()
        with requests.get(audio_url, stream=True, timeout=self.options.request_timeout) as response:
            response.raise_for_status()
            with partial_file.open("wb") as file_obj:
                for chunk in response.iter_content(chunk_size=1024 * 256):
                    if chunk:
                        file_obj.write(chunk)
        partial_file.replace(output_file)

    def _write_audio_data(self, audio_data: Any, output_file: Path) -> None:
        if isinstance(audio_data, str):
            try:
                audio_bytes = base64.b64decode(audio_data, validate=True)
            except ValueError as exc:
                raise CosyVoiceError("CosyVoice audio data was not valid base64.") from exc
        elif isinstance(audio_data, bytes):
            audio_bytes = audio_data
        else:
            raise CosyVoiceError("CosyVoice audio data had an unsupported type.")

        output_file.parent.mkdir(parents=True, exist_ok=True)
        partial_file = output_file.with_name(f"{output_file.name}.part")
        if audio_bytes.startswith(b"RIFF"):
            partial_file.write_bytes(audio_bytes)
        else:
            self._write_pcm_as_wav(audio_bytes, partial_file)
        partial_file.replace(output_file)

    def _write_pcm_as_wav(self, pcm_bytes: bytes, output_file: Path) -> None:
        with wave.open(str(output_file), "wb") as writer:
            writer.setnchannels(1)
            writer.setsampwidth(2)
            writer.setframerate(self.options.sample_rate)
            writer.writeframes(pcm_bytes)

    def _endpoint_url(self) -> str:
        base_url = self.options.base_url.rstrip("/")
        if base_url.endswith(SPEECH_SYNTHESIZER_PATH):
            return base_url
        return f"{base_url}{SPEECH_SYNTHESIZER_PATH}"

    def _is_retryable_status(self, status_code: int) -> bool:
        return status_code >= 500 or status_code == HTTPStatus.REQUEST_TIMEOUT

    def _is_retryable_exception(self, exc: Exception) -> bool:
        message = str(exc).lower()
        return "timeout" in message or "timed out" in message

    def _log_retry(self, attempt: int, max_attempts: int, error: Exception) -> None:
        delay_seconds = min(2**attempt, 10)
        LOGGER.warning(
            "CosyVoice request failed on attempt %s/%s, retrying in %ss: %s",
            attempt,
            max_attempts,
            delay_seconds,
            error,
        )
        time.sleep(delay_seconds)

    def _safe_response(self, response: Any) -> str:
        text = str(response)
        if self.options.api_key:
            text = text.replace(self.options.api_key, "***")
        return text[:1000]


def _get_value(value: Any, key: str) -> Any:
    if value is None:
        return None
    if isinstance(value, dict):
        return value.get(key)
    try:
        return value[key]
    except (KeyError, TypeError):
        pass
    return getattr(value, key, None)
