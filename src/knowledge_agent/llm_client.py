"""Small OpenAI-compatible LLM client used by the knowledge agent."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any


LOGGER = logging.getLogger(__name__)
VALID_LEVELS = {"basic", "advanced"}


class LLMError(RuntimeError):
    pass


@dataclass(frozen=True)
class LLMSessionConfig:
    level: str
    api_key: str
    base_url: str
    model: str
    max_tokens: int


@dataclass(frozen=True)
class LLMLevelClients:
    basic: "LLMClient"
    advanced: "LLMClient"

    def pick(self, level: str) -> "LLMClient":
        normalized = normalize_level(level)
        return self.basic if normalized == "basic" else self.advanced


class LLMClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str = "https://api.openai.com/v1",
        thinking: bool = True,
        reasoning_effort: str = "high",
        max_tokens: int = 8192,
        max_json_retries: int = 3,
        timeout: float = 120.0,
        level: str = "basic",
    ) -> None:
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise LLMError("The 'openai' package is required for LLM calls. Install project dependencies.") from exc

        self._model = model
        self._thinking = thinking
        self._reasoning_effort = reasoning_effort
        self._max_tokens = max_tokens
        self._max_json_retries = max_json_retries
        self._level = normalize_level(level)
        self._client = OpenAI(api_key=api_key, base_url=base_url.rstrip("/"), timeout=timeout)

    @classmethod
    def from_config(
        cls,
        config: LLMSessionConfig,
        *,
        thinking: bool = True,
        reasoning_effort: str = "high",
        max_json_retries: int = 3,
        timeout: float = 120.0,
    ) -> "LLMClient":
        return cls(
            api_key=config.api_key,
            model=config.model,
            base_url=config.base_url,
            thinking=thinking,
            reasoning_effort=reasoning_effort,
            max_tokens=config.max_tokens,
            max_json_retries=max_json_retries,
            timeout=timeout,
            level=config.level,
        )

    def chat_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        current_prompt = user_prompt
        last_error = ""
        last_content = ""

        for attempt in range(1, self._max_json_retries + 1):
            content = self._complete(system_prompt, current_prompt, json_response=True)

            last_content = "" if content is None else str(content)
            try:
                return _parse_json_object(last_content)
            except LLMError as exc:
                last_error = str(exc)
                if attempt >= self._max_json_retries:
                    break
                LOGGER.warning(
                    "Invalid JSON from LLM on attempt %d/%d: %s. Retrying with repair prompt.",
                    attempt,
                    self._max_json_retries,
                    last_error,
                )
                current_prompt = _repair_prompt(user_prompt, last_error, last_content)

        raise LLMError(
            "LLM did not return valid JSON after "
            f"{self._max_json_retries} attempt(s): {last_error}. "
            f"Last content: {_preview(last_content)}"
        )

    def chat_text(self, system_prompt: str, user_prompt: str) -> str:
        """Return plain text from an OpenAI-compatible chat completion."""
        content = self._complete(system_prompt, user_prompt, json_response=False)
        if content is None:
            raise LLMError("LLM returned empty content.")
        return str(content).strip()

    def _complete(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        json_response: bool = True,
    ) -> str | None:
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "max_tokens": self._max_tokens,
        }
        if json_response:
            kwargs["response_format"] = {"type": "json_object"}
        if self._thinking:
            kwargs["thinking"] = {"type": "enabled"}
            kwargs["reasoning_effort"] = self._reasoning_effort
        try:
            response = self._client.chat.completions.create(**kwargs)
        except Exception as exc:
            raise LLMError(f"LLM request failed for {self._level} model {self._model}: {exc}") from exc
        try:
            return response.choices[0].message.content
        except (AttributeError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected LLM response shape: {response}") from exc


def normalize_level(level: str) -> str:
    normalized = (level or "").strip().lower()
    if normalized not in VALID_LEVELS:
        raise ValueError(f"Invalid LLM level: {level}. Expected one of: basic, advanced.")
    return normalized


def make_level_clients(
    basic_config: LLMSessionConfig,
    advanced_config: LLMSessionConfig,
    *,
    basic_thinking: bool,
    advanced_thinking: bool,
    basic_reasoning_effort: str,
    advanced_reasoning_effort: str,
    max_json_retries: int,
) -> LLMLevelClients:
    return LLMLevelClients(
        basic=LLMClient.from_config(
            basic_config,
            thinking=basic_thinking,
            reasoning_effort=basic_reasoning_effort,
            max_json_retries=max_json_retries,
        ),
        advanced=LLMClient.from_config(
            advanced_config,
            thinking=advanced_thinking,
            reasoning_effort=advanced_reasoning_effort,
            max_json_retries=max_json_retries,
        ),
    )


def _parse_json_object(content: str) -> dict[str, Any]:
    stripped = content.strip()
    if not stripped:
        raise LLMError("LLM returned empty content for JSON output.")

    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError as exc:
        _raise_detailed_json_error(stripped, exc)

    if not isinstance(parsed, dict):
        raise LLMError(f"LLM JSON root must be an object, got {type(parsed).__name__}.")
    return parsed


def _raise_detailed_json_error(content: str, exc: json.JSONDecodeError) -> None:
    decoder = json.JSONDecoder()
    try:
        parsed, end_index = decoder.raw_decode(content)
    except json.JSONDecodeError:
        start = content.find("{")
        if start > 0:
            raise LLMError(
                "LLM output has non-JSON text before the first object. "
                f"Original error: {exc.msg} at line {exc.lineno} column {exc.colno}."
            ) from exc
        raise LLMError(
            f"Invalid JSON from LLM: {exc.msg} at line {exc.lineno} column {exc.colno}."
        ) from exc

    trailing = content[end_index:].strip()
    if trailing:
        raise LLMError(
            "Invalid JSON from LLM: extra data after the first JSON object. "
            f"First object type: {type(parsed).__name__}. Trailing preview: {_preview(trailing)}"
        ) from exc
    raise LLMError(
        f"Invalid JSON from LLM: {exc.msg} at line {exc.lineno} column {exc.colno}."
    ) from exc


def _repair_prompt(original_prompt: str, error: str, content: str) -> str:
    return (
        f"{original_prompt}\n\n"
        "上一次回复不是合法 JSON，不能被解析。请根据以下错误重新生成。\n"
        f"JSON 解析错误：{error}\n"
        f"上一次非法输出片段：{_preview(content, limit=1200)}\n\n"
        "请只输出一个合法 JSON object。不要输出 Markdown，不要使用代码块，不要在 JSON 前后添加任何解释文字。"
    )


def _preview(content: str, limit: int = 500) -> str:
    compact = re.sub(r"\s+", " ", content).strip()
    return compact if len(compact) <= limit else f"{compact[:limit]}..."
