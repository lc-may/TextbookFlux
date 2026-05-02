"""Command-line interface for generating TTS podcast MP3 files."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import shutil
import sys

from .audio import (
    AudioPart,
    AudioProcessingError,
    SilencePart,
    WavPart,
    concatenate_wav,
    encode_wav_to_mp3,
    is_readable_wav,
)
from .config import TTSSettings, build_settings, load_key_value_file
from .providers import SynthesisRequest, TTSEngine, TTSError, build_tts_engine
from .script_parser import ScriptSegment, parse_script
from .state import (
    SegmentState,
    cache_fingerprint,
    completed_state_for,
    load_state,
    save_state,
    state_matches_segment,
)


LOGGER = logging.getLogger(__name__)
DEFAULT_INPUT_FILE = Path("audio-md/中国古代史播客讲解.txt")
DEFAULT_OUTPUT_DIR = Path("out/qwen_tts_podcast")
DEFAULT_CONFIG_FILE = Path(".tts_podcast")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate a single MP3 podcast file with configured TTS voices."
    )
    parser.add_argument(
        "--input-file",
        default=str(DEFAULT_INPUT_FILE),
        help="Podcast script text file to synthesize.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(DEFAULT_OUTPUT_DIR),
        help="Directory for the final MP3 and optional temporary files.",
    )
    parser.add_argument(
        "--output-file",
        default=None,
        help="Final MP3 filename or path. Defaults to <input-file stem>.mp3.",
    )
    parser.add_argument(
        "--config-file",
        default=str(DEFAULT_CONFIG_FILE),
        help="key=value configuration file for TTS settings.",
    )
    parser.add_argument("--api-key", default=None, help="DashScope API key override.")
    parser.add_argument("--base-url", default=None, help="DashScope base URL override.")
    parser.add_argument("--engine", default=None, choices=("qwen", "cosyvoice"), help="TTS engine.")
    parser.add_argument("--model", default=None, help="TTS model override.")
    parser.add_argument("--host-voice", default=None, help="Voice parameter for host lines.")
    parser.add_argument("--guest-voice", default=None, help="Voice parameter for guest lines.")
    parser.add_argument("--language-type", default=None, help="Qwen TTS language_type value.")
    parser.add_argument("--sample-rate", type=int, default=None, help="CosyVoice WAV sample rate.")
    parser.add_argument(
        "--section-pause-seconds",
        type=float,
        default=None,
        help="Silence duration inserted before section titles after the first section.",
    )
    parser.add_argument(
        "--mp3-bitrate",
        type=int,
        default=None,
        help="MP3 bitrate in kbps.",
    )
    parser.add_argument(
        "--tts-max-retries",
        type=int,
        default=None,
        help="Maximum retry count for retryable TTS request failures.",
    )
    parser.add_argument(
        "--tts-timeout-seconds",
        type=float,
        default=None,
        help="Timeout in seconds for each TTS request and audio download.",
    )
    parser.add_argument(
        "--instructions",
        default=None,
        help="Optional instruct prompt applied to every segment.",
    )
    parser.add_argument(
        "--optimize-instructions",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Whether Qwen should optimize the instruction prompt.",
    )
    parser.add_argument(
        "--keep-temp",
        action="store_true",
        help="Keep intermediate WAV files. This is the default for resumable runs.",
    )
    parser.add_argument(
        "--clean-temp-on-success",
        action="store_true",
        help="Remove resumable WAV files and state after the MP3 is generated successfully.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse and display planned segments without calling TTS.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"),
        help="Logging level.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=getattr(logging, args.log_level), format="%(levelname)s: %(message)s")

    try:
        return run(args)
    except (OSError, ValueError, AudioProcessingError, TTSError) as exc:
        LOGGER.error("%s", exc)
        return 1
    except KeyboardInterrupt:
        LOGGER.warning("Interrupted by user.")
        return 130


def run(args: argparse.Namespace) -> int:
    config_values = load_key_value_file(Path(args.config_file))
    settings = build_settings(config_values, vars(args))

    input_file = Path(args.input_file)
    if not input_file.exists():
        raise FileNotFoundError(f"Input file does not exist: {input_file}")

    segments = parse_script(
        input_file=input_file,
        host_voice=settings.host_voice,
        guest_voice=settings.guest_voice,
        section_pause_seconds=settings.section_pause_seconds,
    )
    if not segments:
        raise ValueError(f"No speakable podcast segments found in {input_file}")

    if args.dry_run:
        _print_dry_run(input_file, segments, settings)
        return 0

    output_dir = Path(args.output_dir)
    output_mp3 = _resolve_output_mp3(output_dir, args.output_file, input_file)
    temp_dir = output_dir / f".{input_file.stem}_tts_tmp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    state_file = temp_dir / "state.json"
    state = load_state(state_file)

    parts = _prepare_audio_parts(segments, temp_dir, state_file, state, settings)
    merged_wav = temp_dir / "merged.wav"
    concatenate_wav(parts, merged_wav)
    encode_wav_to_mp3(merged_wav, output_mp3, settings.mp3_bitrate)
    LOGGER.info("Generated MP3: %s", output_mp3)

    if args.clean_temp_on_success and temp_dir.exists():
        shutil.rmtree(temp_dir)

    return 0


def _prepare_audio_parts(
    segments: list[ScriptSegment],
    temp_dir: Path,
    state_file: Path,
    state: dict[int, SegmentState],
    settings: TTSSettings,
    synthesizer: TTSEngine | None = None,
) -> list[AudioPart]:
    parts: list[AudioPart] = []
    allow_legacy_cache = settings.engine == "qwen"

    for segment in segments:
        if segment.pause_before_seconds > 0:
            parts.append(SilencePart(segment.pause_before_seconds))

        wav_file = temp_dir / f"segment_{segment.index:04d}_{_safe_role(segment.role)}.wav"
        request = _synthesis_request(segment, settings)
        fingerprint = _segment_fingerprint(segment, settings)
        existing_state = state.get(segment.index)
        if _can_reuse_segment_wav(
            existing_state,
            segment,
            wav_file,
            fingerprint,
            allow_legacy_cache,
        ):
            LOGGER.info(
                "Reusing segment %s/%s: role=%s voice=%s line=%s wav=%s",
                segment.index,
                len(segments),
                segment.role,
                segment.voice,
                segment.source_line,
                wav_file,
            )
            parts.append(WavPart(wav_file))
            continue

        if (
            existing_state is None
            and allow_legacy_cache
            and wav_file.exists()
            and is_readable_wav(wav_file)
        ):
            LOGGER.info(
                "Adopting existing WAV for segment %s/%s: line=%s wav=%s",
                segment.index,
                len(segments),
                segment.source_line,
                wav_file,
            )
            state[segment.index] = completed_state_for(segment, wav_file, fingerprint)
            save_state(state_file, state)
            parts.append(WavPart(wav_file))
            continue

        if synthesizer is None:
            synthesizer = _build_synthesizer(settings)

        LOGGER.info(
            "Synthesizing segment %s/%s: role=%s voice=%s line=%s",
            segment.index,
            len(segments),
            segment.role,
            segment.voice,
            segment.source_line,
        )
        synthesizer.synthesize_to_wav(request, wav_file)
        if not is_readable_wav(wav_file):
            raise TTSError(f"TTS completed but WAV is unreadable: {wav_file}")
        state[segment.index] = completed_state_for(segment, wav_file, fingerprint)
        save_state(state_file, state)
        parts.append(WavPart(wav_file))

    return parts


def _build_synthesizer(settings: TTSSettings) -> TTSEngine:
    return build_tts_engine(settings)


def _synthesis_request(segment: ScriptSegment, settings: TTSSettings) -> SynthesisRequest:
    return SynthesisRequest(
        text=segment.text,
        voice_ref=segment.voice,
        style_instruction=settings.instructions,
        synthesis_language=settings.language_type,
        output_format="wav",
        sample_rate=settings.sample_rate,
    )


def _segment_fingerprint(segment: ScriptSegment, settings: TTSSettings) -> str:
    return cache_fingerprint(
        engine=settings.engine,
        model=settings.model,
        voice_ref=segment.voice,
        style_instruction=settings.instructions,
        synthesis_language=settings.language_type,
        sample_rate=settings.sample_rate,
        output_format="wav",
    )


def _can_reuse_segment_wav(
    existing_state: SegmentState | None,
    segment: ScriptSegment,
    wav_file: Path,
    fingerprint: str,
    allow_legacy_cache: bool,
) -> bool:
    if existing_state is None:
        return False
    return (
        state_matches_segment(
            existing_state,
            segment,
            wav_file,
            fingerprint,
            allow_legacy_fingerprint=allow_legacy_cache,
        )
        and is_readable_wav(wav_file)
    )


def _resolve_output_mp3(output_dir: Path, output_file: str | None, input_file: Path) -> Path:
    if output_file:
        output_path = Path(output_file)
        if output_path.is_absolute():
            return output_path
        return output_dir / output_path
    return output_dir / f"{input_file.stem}.mp3"


def _print_dry_run(input_file: Path, segments: list[ScriptSegment], settings: TTSSettings) -> None:
    section_count = sum(1 for segment in segments if segment.is_section)
    pause_count = sum(1 for segment in segments if segment.pause_before_seconds > 0)
    print(f"Input file: {input_file}")
    print(f"Engine: {settings.engine}")
    print(f"Model: {settings.model}")
    print(f"Base URL: {settings.base_url}")
    print(f"Host voice: {settings.host_voice}")
    print(f"Guest voice: {settings.guest_voice}")
    if settings.engine == "cosyvoice":
        print(f"Sample rate: {settings.sample_rate}")
    print(f"TTS timeout: {settings.tts_timeout_seconds:.1f}s")
    print(f"TTS max retries: {settings.tts_max_retries}")
    print(f"Segments: {len(segments)}")
    print(f"Section title segments: {section_count}")
    print(f"Section pauses: {pause_count} x {settings.section_pause_seconds:.1f}s")
    print("Preview:")
    for segment in segments[:12]:
        pause = f", pause_before={segment.pause_before_seconds:.1f}s" if segment.pause_before_seconds else ""
        text = segment.text if len(segment.text) <= 70 else f"{segment.text[:67]}..."
        print(
            f"  #{segment.index:03d} line={segment.source_line} role={segment.role} "
            f"voice={segment.voice}{pause} text={text}"
        )
    if len(segments) > 12:
        print(f"  ... {len(segments) - 12} more segments")


def _safe_role(role: str) -> str:
    if role == "主持人":
        return "host"
    if role == "嘉宾":
        return "guest"
    return "section"


if __name__ == "__main__":
    sys.exit(main())
