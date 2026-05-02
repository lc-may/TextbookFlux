"""Split podcast script text into banner-delimited blocks and derive slide filenames."""

from __future__ import annotations

from dataclasses import dataclass
import re

from qwen_tts_podcast.script_parser import SECTION_RE


@dataclass(frozen=True)
class ScriptBlock:
    """Inclusive line-number span of non-banner lines in one block."""

    start_line: int
    end_line: int
    heading: str | None


def is_separator_line(raw_line: str) -> bool:
    """Match qwen_tts_podcast.script_parser.parse_script banner skip rule."""
    line = raw_line.strip()
    return bool(line) and set(line) == {"═"}


def split_script_blocks(text: str) -> list[ScriptBlock]:
    lines = text.splitlines()
    current: list[tuple[int, str]] = []
    blocks: list[ScriptBlock] = []
    for line_number, raw in enumerate(lines, start=1):
        if is_separator_line(raw):
            if current:
                blocks.append(_finalize_block(current))
                current = []
            continue
        current.append((line_number, raw))
    if current:
        blocks.append(_finalize_block(current))
    return blocks


def _finalize_block(rows: list[tuple[int, str]]) -> ScriptBlock:
    line_numbers = [num for num, _ in rows]
    start_line = min(line_numbers)
    end_line = max(line_numbers)
    heading: str | None = None
    for _, raw in rows:
        stripped = raw.strip()
        section_match = SECTION_RE.match(stripped)
        if section_match:
            heading = section_match.group(1).strip()
            break
    return ScriptBlock(start_line=start_line, end_line=end_line, heading=heading)


_ILLEGAL_FILENAME_PATTERN = re.compile(r'[/\\:*?"<>|\u0000-\u001f]')


def sanitize_filename_base(title: str) -> str:
    """Turn a heading string into a single path component (ASCII-safe enough for common OS)."""
    normalized = (
        title.replace("：", "_")
        .replace(":", "_")
        .replace("／", "_")
        .replace("/", "_")
        .replace("\\", "_")
        .strip()
    )
    cleaned = _ILLEGAL_FILENAME_PATTERN.sub("_", normalized)
    collapsed = re.sub(r"_+", "_", cleaned).strip("_")
    return collapsed or "unnamed"
