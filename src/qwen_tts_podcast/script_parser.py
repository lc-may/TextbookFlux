"""Podcast script parsing."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re


SPEAKER_RE = re.compile(r"^(主持人|嘉宾)：\s*(.+?)\s*$")
SECTION_RE = re.compile(r"^【(.+?)】$")
SKIPPED_SECTION_TITLES = {"播客结束"}


@dataclass(frozen=True)
class ScriptSegment:
    index: int
    role: str
    text: str
    voice: str
    source_line: int
    is_section: bool = False
    pause_before_seconds: float = 0.0


def parse_script(
    input_file: Path,
    host_voice: str,
    guest_voice: str,
    section_pause_seconds: float,
) -> list[ScriptSegment]:
    segments: list[ScriptSegment] = []
    for line_number, raw_line in enumerate(input_file.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line or set(line) == {"═"}:
            continue

        section_match = SECTION_RE.match(line)
        if section_match:
            section_title = section_match.group(1).strip()
            if section_title and section_title not in SKIPPED_SECTION_TITLES:
                segments.append(
                    ScriptSegment(
                        index=len(segments) + 1,
                        role="section",
                        text=section_title,
                        voice=host_voice,
                        source_line=line_number,
                        is_section=True,
                        pause_before_seconds=section_pause_seconds if segments else 0.0,
                    )
                )
            continue

        speaker_match = SPEAKER_RE.match(line)
        if speaker_match:
            speaker, text = speaker_match.groups()
            segments.append(
                ScriptSegment(
                    index=len(segments) + 1,
                    role=speaker,
                    text=text.strip(),
                    voice=host_voice if speaker == "主持人" else guest_voice,
                    source_line=line_number,
                )
            )

    return segments
