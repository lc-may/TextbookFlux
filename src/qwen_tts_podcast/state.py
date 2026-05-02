"""Resume state for podcast TTS generation."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Any

from .script_parser import ScriptSegment


STATE_VERSION = 1


@dataclass(frozen=True)
class SegmentState:
    index: int
    role: str
    voice: str
    source_line: int
    text_hash: str
    wav_file: str
    completed: bool
    fingerprint: str | None = None


def segment_text_hash(segment: ScriptSegment) -> str:
    return hashlib.sha256(segment.text.encode("utf-8")).hexdigest()


def cache_fingerprint(
    *,
    engine: str,
    model: str,
    voice_ref: str,
    style_instruction: str | None,
    synthesis_language: str | None,
    sample_rate: int,
    output_format: str = "wav",
) -> str:
    payload = {
        "engine": engine,
        "model": model,
        "voice_ref": voice_ref,
        "style_instruction": style_instruction or "",
        "synthesis_language": synthesis_language or "",
        "sample_rate": sample_rate,
        "output_format": output_format,
    }
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def load_state(state_file: Path) -> dict[int, SegmentState]:
    if not state_file.exists():
        return {}

    payload = json.loads(state_file.read_text(encoding="utf-8"))
    segments = payload.get("segments", [])
    state: dict[int, SegmentState] = {}
    for raw_segment in segments:
        segment = SegmentState(
            index=int(raw_segment["index"]),
            role=str(raw_segment["role"]),
            voice=str(raw_segment["voice"]),
            source_line=int(raw_segment["source_line"]),
            text_hash=str(raw_segment["text_hash"]),
            wav_file=str(raw_segment["wav_file"]),
            completed=bool(raw_segment["completed"]),
            fingerprint=(
                str(raw_segment["fingerprint"])
                if raw_segment.get("fingerprint") is not None
                else None
            ),
        )
        state[segment.index] = segment
    return state


def save_state(state_file: Path, state: dict[int, SegmentState]) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "version": STATE_VERSION,
        "last_completed_segment": _last_completed_segment(state),
        "segments": [
            {
                "index": segment.index,
                "role": segment.role,
                "voice": segment.voice,
                "source_line": segment.source_line,
                "text_hash": segment.text_hash,
                "wav_file": segment.wav_file,
                "completed": segment.completed,
                "fingerprint": segment.fingerprint,
            }
            for segment in sorted(state.values(), key=lambda item: item.index)
        ],
    }
    state_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def completed_state_for(
    segment: ScriptSegment,
    wav_file: Path,
    fingerprint: str | None = None,
) -> SegmentState:
    return SegmentState(
        index=segment.index,
        role=segment.role,
        voice=segment.voice,
        source_line=segment.source_line,
        text_hash=segment_text_hash(segment),
        wav_file=wav_file.name,
        completed=True,
        fingerprint=fingerprint,
    )


def state_matches_segment(
    state: SegmentState,
    segment: ScriptSegment,
    wav_file: Path,
    fingerprint: str | None = None,
    allow_legacy_fingerprint: bool = False,
) -> bool:
    base_match = (
        state.completed
        and state.index == segment.index
        and state.role == segment.role
        and state.voice == segment.voice
        and state.source_line == segment.source_line
        and state.text_hash == segment_text_hash(segment)
        and state.wav_file == wav_file.name
    )
    if not base_match:
        return False
    if state.fingerprint is None:
        return allow_legacy_fingerprint
    return fingerprint is not None and state.fingerprint == fingerprint


def _last_completed_segment(state: dict[int, SegmentState]) -> dict[str, int] | None:
    completed = [segment for segment in state.values() if segment.completed]
    if not completed:
        return None
    last_segment = max(completed, key=lambda item: item.index)
    return {"index": last_segment.index, "source_line": last_segment.source_line}
