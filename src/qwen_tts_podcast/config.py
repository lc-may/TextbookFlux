"""Configuration loading for the Qwen TTS podcast CLI."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Mapping


DEFAULT_BASE_URL = "https://dashscope.aliyuncs.com/api/v1"
DEFAULT_ENGINE = "qwen"
DEFAULT_MODEL = "qwen3-tts-instruct-flash"
DEFAULT_HOST_VOICE = "Chelsie"
DEFAULT_GUEST_VOICE = "Moon"
DEFAULT_LANGUAGE_TYPE = "Chinese"
DEFAULT_SAMPLE_RATE = 24000
DEFAULT_SECTION_PAUSE_SECONDS = 3.0
DEFAULT_MP3_BITRATE = 128
DEFAULT_TTS_MAX_RETRIES = 3
DEFAULT_TTS_TIMEOUT_SECONDS = 60.0

SUPPORTED_ENGINES = {"qwen", "cosyvoice"}
COSYVOICE_SYSTEM_VOICES = {
    "longanyang",
    "longanhuan",
    "longyingjing_v3",
    "longxiaochun_v2",
}
COSYVOICE_SYSTEM_VOICE_PREFIXES = ("longan", "longying", "longxiao")


@dataclass(frozen=True)
class TTSSettings:
    api_key: str
    base_url: str
    engine: str
    model: str
    host_voice: str
    guest_voice: str
    language_type: str
    sample_rate: int
    section_pause_seconds: float
    mp3_bitrate: int
    tts_max_retries: int
    tts_timeout_seconds: float
    instructions: str | None = None
    optimize_instructions: bool = False


def load_key_value_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}

    values: dict[str, str] = {}
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError(f"Invalid config line {line_number}: expected key=value")
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            raise ValueError(f"Invalid config line {line_number}: empty key")
        values[_normalize_key(key)] = value.strip()
    return values


def build_settings(config_values: Mapping[str, str], overrides: Mapping[str, object]) -> TTSSettings:
    api_key = _text_option(
        overrides,
        config_values,
        "api_key",
        os.getenv("DASHSCOPE_API_KEY", ""),
        aliases=("dashscope_api_key",),
    )
    explicit_engine = _override_value(overrides, "engine") is not None or _config_value(
        config_values, "engine"
    ) is not None
    engine = _text_option(overrides, config_values, "engine", DEFAULT_ENGINE).lower()
    model = _text_option(overrides, config_values, "model", DEFAULT_MODEL)
    settings = TTSSettings(
        api_key=api_key,
        base_url=_text_option(overrides, config_values, "base_url", DEFAULT_BASE_URL),
        engine=engine,
        model=model,
        host_voice=_text_option(overrides, config_values, "host_voice", DEFAULT_HOST_VOICE),
        guest_voice=_text_option(overrides, config_values, "guest_voice", DEFAULT_GUEST_VOICE),
        language_type=_text_option(
            overrides, config_values, "language_type", DEFAULT_LANGUAGE_TYPE
        ),
        sample_rate=_int_option(
            overrides,
            config_values,
            "sample_rate",
            DEFAULT_SAMPLE_RATE,
        ),
        section_pause_seconds=_float_option(
            overrides,
            config_values,
            "section_pause_seconds",
            DEFAULT_SECTION_PAUSE_SECONDS,
        ),
        mp3_bitrate=_int_option(
            overrides,
            config_values,
            "mp3_bitrate",
            DEFAULT_MP3_BITRATE,
        ),
        tts_max_retries=_int_option(
            overrides,
            config_values,
            "tts_max_retries",
            DEFAULT_TTS_MAX_RETRIES,
        ),
        tts_timeout_seconds=_float_option(
            overrides,
            config_values,
            "tts_timeout_seconds",
            DEFAULT_TTS_TIMEOUT_SECONDS,
        ),
        instructions=_optional_text_option(overrides, config_values, "instructions"),
        optimize_instructions=_bool_option(
            overrides,
            config_values,
            "optimize_instructions",
            False,
        ),
    )
    _validate_settings(settings, explicit_engine=explicit_engine)
    return settings


def _validate_settings(settings: TTSSettings, explicit_engine: bool) -> None:
    if settings.engine not in SUPPORTED_ENGINES:
        raise ValueError(
            f"Unsupported TTS engine: {settings.engine}. Expected one of: {', '.join(sorted(SUPPORTED_ENGINES))}"
        )
    model = settings.model.lower()
    is_cosyvoice_model = model.startswith("cosyvoice-")
    if is_cosyvoice_model and not explicit_engine:
        raise ValueError("CosyVoice models require explicit engine=cosyvoice.")
    if settings.engine == "qwen" and is_cosyvoice_model:
        raise ValueError("CosyVoice models cannot be used with engine=qwen; set engine=cosyvoice.")
    if settings.engine == "cosyvoice" and not is_cosyvoice_model:
        raise ValueError("engine=cosyvoice requires a cosyvoice-* model.")
    if settings.engine == "cosyvoice" and settings.sample_rate not in {
        8000,
        16000,
        22050,
        24000,
        44100,
        48000,
    }:
        raise ValueError("CosyVoice sample_rate must be one of: 8000, 16000, 22050, 24000, 44100, 48000.")
    if settings.engine == "cosyvoice" and model.startswith("cosyvoice-v3.5"):
        system_voices = [
            voice
            for voice in (settings.host_voice, settings.guest_voice)
            if _is_known_cosyvoice_system_voice(voice)
        ]
        if system_voices:
            raise ValueError(
                "cosyvoice-v3.5 models do not support system voices; use custom voice_id values. "
                f"Invalid voice(s): {', '.join(system_voices)}"
            )


def _is_known_cosyvoice_system_voice(voice: str) -> bool:
    normalized = voice.lower()
    return normalized in COSYVOICE_SYSTEM_VOICES or normalized.startswith(
        COSYVOICE_SYSTEM_VOICE_PREFIXES
    )


def _normalize_key(key: str) -> str:
    return key.strip().lower().replace("-", "_")


def _override_value(overrides: Mapping[str, object], key: str) -> object | None:
    value = overrides.get(key)
    if value is None:
        return None
    if isinstance(value, str) and value == "":
        return None
    return value


def _config_value(
    config_values: Mapping[str, str], key: str, aliases: tuple[str, ...] = ()
) -> str | None:
    for candidate in (key, *aliases):
        value = config_values.get(candidate)
        if value:
            return value
    return None


def _text_option(
    overrides: Mapping[str, object],
    config_values: Mapping[str, str],
    key: str,
    default: str,
    aliases: tuple[str, ...] = (),
) -> str:
    override = _override_value(overrides, key)
    if override is not None:
        return str(override)
    config_value = _config_value(config_values, key, aliases)
    if config_value is not None:
        return config_value
    return default


def _optional_text_option(
    overrides: Mapping[str, object],
    config_values: Mapping[str, str],
    key: str,
) -> str | None:
    override = _override_value(overrides, key)
    if override is not None:
        return str(override)
    return _config_value(config_values, key)


def _float_option(
    overrides: Mapping[str, object],
    config_values: Mapping[str, str],
    key: str,
    default: float,
) -> float:
    value = _override_value(overrides, key)
    if value is None:
        value = _config_value(config_values, key)
    if value is None:
        return default
    return float(value)


def _int_option(
    overrides: Mapping[str, object],
    config_values: Mapping[str, str],
    key: str,
    default: int,
) -> int:
    value = _override_value(overrides, key)
    if value is None:
        value = _config_value(config_values, key)
    if value is None:
        return default
    return int(value)


def _bool_option(
    overrides: Mapping[str, object],
    config_values: Mapping[str, str],
    key: str,
    default: bool,
) -> bool:
    value = _override_value(overrides, key)
    if value is None:
        value = _config_value(config_values, key)
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"Invalid boolean value for {key}: {value}")
