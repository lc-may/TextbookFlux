"""Build a textbook outline from normalized MinerU blocks."""

from __future__ import annotations

import re

from .models import DocumentBlock, Section, TextbookDocument


UNIT_RE = re.compile(r"^第[一二三四五六七八九十]+单元")
LESSON_RE = re.compile(r"^第\d+课")
TOC_LINE_RE = re.compile(r"^第\d+课.+\d+$")
APPENDIX_RE = re.compile(r"^附录")
NOISE_TITLES = {"目录"}
SPECIAL_SECTION_TITLES = {"相关史事", "问题思考", "材料研读", "课后活动", "知识拓展", "活动课"}


def build_outline(document: TextbookDocument) -> Section:
    root = Section(title=document.title, kind="book", level=0)
    stack: list[Section] = [root]
    in_toc = False
    lesson_heading_pending: Section | None = None

    for block in document.blocks:
        text = block.text.strip()
        if not text and block.image_path:
            _current_section(stack).images.append(block.image_path)
            continue
        if not text:
            continue

        if text in NOISE_TITLES:
            in_toc = True
            continue
        if in_toc and _starts_body(text, block):
            in_toc = False
        if in_toc or TOC_LINE_RE.match(text):
            continue

        if lesson_heading_pending is not None and _is_lesson_subtitle(block, text):
            lesson_heading_pending.title = f"{lesson_heading_pending.title} {text}"
            lesson_heading_pending = None
            continue

        section_kind = _classify_heading(text, block)
        if section_kind:
            level = _section_level(section_kind)
            section = Section(
                title=text,
                kind=section_kind,
                level=level,
                start_page=block.page_idx,
                end_page=block.page_idx,
            )
            _push_section(stack, section)
            lesson_heading_pending = section if section_kind == "lesson" else None
            continue

        lesson_heading_pending = None
        current = _current_section(stack)
        current.content.append(text)
        _extend_end_page(stack, block.page_idx)

    return root


def flatten_sections(section: Section) -> list[Section]:
    result = [section]
    for child in section.children:
        result.extend(flatten_sections(child))
    return result


def lesson_sections(outline: Section) -> list[Section]:
    return [section for section in flatten_sections(outline) if section.kind == "lesson"]


def _starts_body(text: str, block: DocumentBlock) -> bool:
    return UNIT_RE.match(text) is not None and block.page_idx > 3


def _classify_heading(text: str, block: DocumentBlock) -> str | None:
    if UNIT_RE.match(text):
        return "unit"
    if LESSON_RE.match(text):
        return "lesson"
    if APPENDIX_RE.match(text):
        return "appendix"
    if block.block_type == "title":
        if text in SPECIAL_SECTION_TITLES or len(text) <= 24:
            return "section"
    return None


def _section_level(kind: str) -> int:
    return {
        "unit": 1,
        "lesson": 2,
        "appendix": 1,
        "section": 3,
    }.get(kind, 3)


def _push_section(stack: list[Section], section: Section) -> None:
    while stack and stack[-1].level >= section.level:
        stack.pop()
    stack[-1].children.append(section)
    stack.append(section)


def _current_section(stack: list[Section]) -> Section:
    return stack[-1]


def _extend_end_page(stack: list[Section], page_idx: int) -> None:
    for section in stack:
        section.end_page = page_idx if section.end_page is None else max(section.end_page, page_idx)


def _is_lesson_subtitle(block: DocumentBlock, text: str) -> bool:
    return block.block_type == "title" and not UNIT_RE.match(text) and not LESSON_RE.match(text)
