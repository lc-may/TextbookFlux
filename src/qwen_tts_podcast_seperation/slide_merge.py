"""Map script blocks to TTS segment WAVs and merge each block to one MP3."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import tempfile
from pathlib import Path

from qwen_tts_podcast.audio import (
    AudioProcessingError,
    WavPart,
    concatenate_wav,
    encode_wav_to_mp3,
    is_readable_wav,
)
from qwen_tts_podcast.state import SegmentState

from .blocks import ScriptBlock


LOGGER = logging.getLogger(__name__)


class SlideSeparationError(RuntimeError):
    """Raised when slide merge prerequisites fail."""


@dataclass(frozen=True)
class SlidePlan:
    slide_index: int
    block: ScriptBlock
    segments: list[SegmentState]
    wav_paths: list[Path]
    merged_segment_indexes: list[int]
    output_mp3: Path


def segments_in_block(block: ScriptBlock, state: dict[int, SegmentState]) -> list[SegmentState]:
    return sorted(
        (s for s in state.values() if block.start_line <= s.source_line <= block.end_line),
        key=lambda s: s.index,
    )


def build_slide_plans(
    blocks: list[ScriptBlock],
    tts_tmp: Path,
    state: dict[int, SegmentState],
    skip_incomplete: bool,
) -> list[SlidePlan]:
    slide_plans: list[SlidePlan] = []
    slide_index = 0
    for block in blocks:
        segs = segments_in_block(block, state)
        if not segs:
            continue
        wav_paths: list[Path] = []
        merged_indexes: list[int] = []
        skipped: list[str] = []
        for seg in segs:
            wav_path = tts_tmp / seg.wav_file
            if seg.completed and wav_path.is_file() and is_readable_wav(wav_path):
                wav_paths.append(wav_path)
                merged_indexes.append(seg.index)
                continue
            msg = (
                f"segment index={seg.index} line={seg.source_line} "
                f"wav={seg.wav_file!r} completed={seg.completed} exists={wav_path.is_file()}"
            )
            if skip_incomplete:
                skipped.append(msg)
                continue
            raise SlideSeparationError(f"Incomplete or missing WAV: {msg}")
        if skipped:
            for line in skipped:
                LOGGER.warning("Skipping incomplete segment: %s", line)
        if not wav_paths:
            LOGGER.warning(
                "Block lines %s-%s has no usable WAVs; skipping slide.",
                block.start_line,
                block.end_line,
            )
            continue
        slide_index += 1
        filename = f"slide_{slide_index:03d}.mp3"
        slide_plans.append(
            SlidePlan(
                slide_index=slide_index,
                block=block,
                segments=segs,
                wav_paths=wav_paths,
                merged_segment_indexes=merged_indexes,
                output_mp3=Path(filename),
            )
        )
    return slide_plans


def run_merge_slides(
    plans: list[SlidePlan],
    output_dir: Path,
    mp3_bitrate: int,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    for plan in plans:
        parts = [WavPart(path=p) for p in plan.wav_paths]
        out_mp3 = output_dir / plan.output_mp3.name
        with tempfile.NamedTemporaryFile(suffix=".wav", dir=output_dir, delete=False) as tmp:
            merged_wav = Path(tmp.name)
        try:
            concatenate_wav(parts, merged_wav)
            encode_wav_to_mp3(merged_wav, out_mp3, mp3_bitrate)
        except AudioProcessingError as exc:
            raise SlideSeparationError(str(exc)) from exc
        finally:
            try:
                merged_wav.unlink(missing_ok=True)
            except OSError as exc:
                LOGGER.warning("Could not remove temp WAV %s: %s", merged_wav, exc)


def log_plan_dry_run(plans: list[SlidePlan], output_dir: Path) -> None:
    for plan in plans:
        rel_wavs = [p.name for p in plan.wav_paths]
        seg_indexes = [s.index for s in plan.segments]
        heading = plan.block.heading or "(none)"
        lines = [
            f"{plan.output_mp3.stem}: lines {plan.block.start_line}-{plan.block.end_line} "
            f"heading={heading!r}",
            f"  -> {output_dir / plan.output_mp3.name}",
            f"  segment_indexes: {seg_indexes}",
            f"  merged_segment_indexes: {plan.merged_segment_indexes}",
            f"  merged_wavs: {rel_wavs}",
        ]
        print("\n".join(lines))
