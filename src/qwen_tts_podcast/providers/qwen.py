"""DashScope SDK Qwen TTS provider."""

from __future__ import annotations

from dataclasses import dataclass
from http import HTTPStatus
import logging
from pathlib import Path
import time
from typing import Any

from .base import SynthesisRequest, TTSError


LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class QwenSynthesizerOptions:
    api_key: str
    base_url: str
    model: str
    language_type: str
    instructions: str | None = None
    optimize_instructions: bool = False
    request_timeout: float = 60.0
    max_retries: int = 3


class QwenTTSError(TTSError):
    """Raised when Qwen TTS synthesis fails."""


class QwenConversationProvider:
    def __init__(self, options: QwenSynthesizerOptions) -> None:
        if not options.api_key:
            raise QwenTTSError("Missing DASHSCOPE_API_KEY in .tts_podcast or environment.")
        self.options = options

        try:
            import dashscope
        except ImportError as exc:
            raise QwenTTSError("Missing dependency: dashscope. Run python3 -m pip install -e .") from exc

        dashscope.base_http_api_url = options.base_url
        self._dashscope = dashscope

    def synthesize_to_wav(self, request: SynthesisRequest, output_file: Path) -> str:
        kwargs = self._build_dashscope_call_kwargs(
            text=request.text,
            voice=request.voice_ref,
            instructions=request.style_instruction,
        )
        response = self._call_with_retries(kwargs)
        audio_url = self._extract_audio_url(response)
        if not audio_url:
            raise QwenTTSError(f"TTS response did not include an audio URL: {self._safe_response(response)}")

        self._download(audio_url, output_file)
        return audio_url

    def _build_dashscope_call_kwargs(
        self,
        text: str,
        voice: str,
        instructions: str | None = None,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": self.options.model,
            "api_key": self.options.api_key,
            "text": text,
            "voice": voice,
            "language_type": self.options.language_type,
            "stream": False,
            "timeout": self.options.request_timeout,
        }
        instruction_text = instructions if instructions is not None else self.options.instructions
        if instruction_text:
            kwargs["instructions"] = instruction_text
            kwargs["optimize_instructions"] = self.options.optimize_instructions
        return kwargs

    def _call_with_retries(self, kwargs: dict[str, Any]) -> Any:
        max_retries = max(0, self.options.max_retries)
        max_attempts = max_retries + 1
        last_error: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                response = self._dashscope.MultiModalConversation.call(**kwargs)
                if self._is_response_error(response):
                    error = self._response_error(response)
                    if self._is_retryable_response(response) and attempt < max_attempts:
                        self._log_retry(attempt, max_attempts, error)
                        continue
                    raise error
                return response
            except Exception as exc:
                if isinstance(exc, QwenTTSError):
                    raise
                if self._is_retryable_exception(exc) and attempt < max_attempts:
                    last_error = exc
                    self._log_retry(attempt, max_attempts, exc)
                    continue
                raise QwenTTSError(f"TTS request failed: {exc}") from exc
        raise QwenTTSError(f"TTS request failed after retries: {last_error}")

    def _download(self, audio_url: str, output_file: Path) -> None:
        try:
            import requests
        except ImportError as exc:
            raise QwenTTSError("Missing dependency: requests. Run python3 -m pip install -e .") from exc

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

    def _is_response_error(self, response: Any) -> bool:
        status_code = _get_value(response, "status_code")
        if status_code is None:
            return False
        try:
            status_int = int(status_code)
        except (TypeError, ValueError):
            return False
        return status_int != HTTPStatus.OK

    def _response_error(self, response: Any) -> QwenTTSError:
        status_code = _get_value(response, "status_code")
        code = _get_value(response, "code") or "unknown"
        message = _get_value(response, "message") or self._safe_response(response)
        return QwenTTSError(f"TTS request failed: status={status_code}, code={code}, message={message}")

    def _is_retryable_response(self, response: Any) -> bool:
        status_code = _get_value(response, "status_code")
        code = str(_get_value(response, "code") or "").lower()
        message = str(_get_value(response, "message") or "").lower()
        try:
            status_int = int(status_code)
        except (TypeError, ValueError):
            status_int = 0
        return status_int >= 500 or "timeout" in code or "timeout" in message

    def _is_retryable_exception(self, exc: Exception) -> bool:
        message = str(exc).lower()
        return "timeout" in message or "timed out" in message

    def _log_retry(self, attempt: int, max_attempts: int, error: Exception) -> None:
        delay_seconds = min(2**attempt, 10)
        LOGGER.warning(
            "TTS request failed on attempt %s/%s, retrying in %ss: %s",
            attempt,
            max_attempts,
            delay_seconds,
            error,
        )
        time.sleep(delay_seconds)

    def _extract_audio_url(self, response: Any) -> str | None:
        output = _get_value(response, "output")
        audio = _get_value(output, "audio")
        url = _get_value(audio, "url")
        return str(url) if url else None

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
