"""Shared two-level LLM session configuration helpers."""

from __future__ import annotations

import argparse
import os
from typing import Any

from .llm_client import LLMSessionConfig, LLMLevelClients, make_level_clients, normalize_level


def add_session_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--basic-api-key", default=None, help="API key for the basic LLM session.")
    parser.add_argument("--basic-base-url", default=None, help="OpenAI-compatible base URL for basic session.")
    parser.add_argument("--basic-model", default=None, help="Model name for the basic LLM session.")
    parser.add_argument("--basic-max-tokens", type=int, default=None, help="max_tokens for basic session.")
    parser.add_argument("--advanced-api-key", default=None, help="API key for the advanced LLM session.")
    parser.add_argument("--advanced-base-url", default=None, help="OpenAI-compatible base URL for advanced session.")
    parser.add_argument("--advanced-model", default=None, help="Model name for the advanced LLM session.")
    parser.add_argument("--advanced-max-tokens", type=int, default=None, help="max_tokens for advanced session.")


def add_common_llm_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--max-json-retries", type=int, default=None, help="JSON repair retries.")
    parser.add_argument(
        "--thinking-mode",
        choices=("auto", "on", "off"),
        default="auto",
        help="Send provider-specific thinking parameters.",
    )
    parser.add_argument("--reasoning-effort", default=None, help="Provider-specific reasoning effort.")


def build_level_clients(args: argparse.Namespace, config: dict[str, str]) -> LLMLevelClients:
    max_json_retries = positive_int(
        args.max_json_retries,
        config_int(config, "max-json-retries", 3),
        "max-json-retries",
    )
    return make_level_clients(
        _session_config("basic", args, config),
        _session_config("advanced", args, config),
        basic_thinking=session_thinking_enabled("basic", args, config),
        advanced_thinking=session_thinking_enabled("advanced", args, config),
        basic_reasoning_effort=session_reasoning_effort("basic", args, config),
        advanced_reasoning_effort=session_reasoning_effort("advanced", args, config),
        max_json_retries=max_json_retries,
    )


def level_value(
    cli_value: str | None,
    config: dict[str, str],
    keys: tuple[str, ...],
    default: str,
) -> str:
    if cli_value:
        return normalize_level(cli_value)
    for key in keys:
        value = config.get(key)
        if value:
            return normalize_level(value)
    return normalize_level(default)


def config_bool(config: dict[str, str], key: str, default: bool) -> bool:
    raw_value = config.get(key)
    if raw_value is None:
        return default
    value = raw_value.strip().lower()
    if value in {"1", "true", "yes", "on", "enabled"}:
        return True
    if value in {"0", "false", "no", "off", "disabled"}:
        return False
    raise ValueError(f"Invalid boolean value for {key}: {raw_value}")


def config_int(config: dict[str, str], key: str, default: int) -> int:
    raw_value = config.get(key)
    if raw_value is None:
        return default
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ValueError(f"Invalid integer value for {key}: {raw_value}") from exc
    return positive_int(value, default, key)


def positive_int(value: int | None, default: int, name: str) -> int:
    result = default if value is None else value
    if result < 1:
        raise ValueError(f"{name} must be greater than 0.")
    return result


def thinking_enabled(mode: str, config: dict[str, str]) -> bool:
    if mode == "on":
        return True
    if mode == "off":
        return False
    return config_bool(config, "thinking-mode", False)


def session_thinking_enabled(level: str, args: argparse.Namespace, config: dict[str, str]) -> bool:
    """Respect CLI --thinking-mode; on auto, use {level}-thinking-mode then global thinking-mode."""
    mode = (args.thinking_mode or "auto").strip().lower()
    if mode == "on":
        return True
    if mode == "off":
        return False
    per_key = f"{level}-thinking-mode"
    if per_key in config and config[per_key].strip():
        return config_bool(config, per_key, False)
    return thinking_enabled("auto", config)


def session_reasoning_effort(level: str, args: argparse.Namespace, config: dict[str, str]) -> str:
    """CLI --reasoning-effort overrides both sessions; else {level}-reasoning-effort, else reasoning-effort."""
    if args.reasoning_effort and str(args.reasoning_effort).strip():
        return str(args.reasoning_effort).strip()
    per = config.get(f"{level}-reasoning-effort")
    if per and per.strip():
        return per.strip()
    fallback = config.get("reasoning-effort")
    if fallback and fallback.strip():
        return fallback.strip()
    return "high"


def _session_config(level: str, args: argparse.Namespace, config: dict[str, str]) -> LLMSessionConfig:
    api_key = _session_value(
        level,
        "api-key",
        getattr(args, f"{level}_api_key"),
        config,
        env_names=(f"{level.upper()}_OPENAI_API_KEY",),
    )
    base_url = _session_value(
        level,
        "base-url",
        getattr(args, f"{level}_base_url"),
        config,
        env_names=(f"{level.upper()}_OPENAI_BASE_URL",),
        default="https://api.openai.com/v1",
    )
    model = _session_value(
        level,
        "model",
        getattr(args, f"{level}_model"),
        config,
        env_names=(f"{level.upper()}_OPENAI_MODEL",),
    )
    max_tokens_raw = _session_value(
        level,
        "max-tokens",
        getattr(args, f"{level}_max_tokens"),
        config,
        env_names=(f"{level.upper()}_OPENAI_MAX_TOKENS",),
        default="8192" if level == "basic" else "32768",
    )
    missing = [
        name
        for name, value in {
            f"{level}-api-key": api_key,
            f"{level}-base-url": base_url,
            f"{level}-model": model,
        }.items()
        if not value
    ]
    if missing:
        raise ValueError("Missing LLM session config: " + ", ".join(missing))
    try:
        max_tokens = int(max_tokens_raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {level}-max-tokens: {max_tokens_raw}") from exc
    return LLMSessionConfig(
        level=level,
        api_key=str(api_key),
        base_url=str(base_url),
        model=str(model),
        max_tokens=positive_int(max_tokens, 8192, f"{level}-max-tokens"),
    )


def _session_value(
    level: str,
    field: str,
    cli_value: Any,
    config: dict[str, str],
    *,
    env_names: tuple[str, ...],
    default: str = "",
) -> str:
    if cli_value:
        return str(cli_value).strip()
    for key in (f"{level}-{field}", f"{level}_{field.replace('-', '_')}"):
        value = config.get(key)
        if value:
            return value.strip()
    for env_name in env_names:
        value = os.getenv(env_name, "").strip()
        if value:
            return value
    return default
