"""Parse MinerU textbook output into a lesson-oriented index."""

from __future__ import annotations

import re
from pathlib import Path

from .loader import load_textbook
from .models import DocumentBlock
from .textbook_profile import default_book_profile
from .textbook_schema import BookProfile, ImageRef, Lesson, Sidebar, TextbookIndex, TextbookSection, Unit


NOISE_TITLES = {"附录"}


def parse_textbook_index(input_dir: Path, profile: BookProfile | None = None) -> TextbookIndex:
    """Build a structured index from a MinerU output directory."""
    profile = profile or default_book_profile()
    document = load_textbook(input_dir)
    images_dir = input_dir / profile.image_dir
    index = TextbookIndex(
        title=profile.book_title or _clean_book_title(document.title, input_dir.name),
        source_dir=str(input_dir),
        images_dir=str(images_dir),
    )

    current_unit: Unit | None = None
    current_lesson: Lesson | None = None
    current_section: TextbookSection | None = None
    current_sidebar: Sidebar | None = None
    pending_lesson_title = False
    in_toc = False
    toc_saw_appendix = False

    for block in document.blocks:
        text = block.text.strip()

        if text in set(profile.toc_titles):
            in_toc = True
            toc_saw_appendix = False
            continue
        if in_toc:
            if any(marker and marker in text for marker in profile.toc_end_markers):
                toc_saw_appendix = True
                continue
            if _is_body_start(block, text, profile) and (toc_saw_appendix or block.page_idx > 3):
                in_toc = False
            else:
                continue

        if block.image_path:
            image = _image_ref(input_dir, block)
            index.images.append(image)
            if current_sidebar is not None:
                current_sidebar.images.append(image)
            elif current_section is not None:
                current_section.images.append(image)
            elif current_lesson is not None:
                current_lesson.images.append(image)
            continue

        if not text:
            continue

        if _is_ignored_title(block, text):
            continue

        if _matches_any(profile.unit_patterns, text):
            current_unit = Unit(title=text, start_page=block.page_idx, end_page=block.page_idx)
            index.units.append(current_unit)
            current_lesson = None
            current_section = None
            current_sidebar = None
            pending_lesson_title = False
            continue

        lesson_match = _match_lesson(profile, text)
        if lesson_match:
            if current_unit is None:
                current_unit = Unit(title="未分单元", start_page=block.page_idx)
                index.units.append(current_unit)
            lesson_number, lesson_title = lesson_match
            current_lesson = Lesson(
                number=lesson_number,
                title=lesson_title,
                start_page=block.page_idx,
                end_page=block.page_idx,
            )
            current_unit.lessons.append(current_lesson)
            _extend_unit(current_unit, block.page_idx)
            current_section = None
            current_sidebar = None
            pending_lesson_title = not lesson_title
            continue

        if pending_lesson_title and current_lesson is not None and block.block_type == "title":
            current_lesson.title = text
            pending_lesson_title = False
            _extend_lesson(current_lesson, block.page_idx)
            continue

        if current_unit is not None and current_lesson is None and block.block_type == "title":
            current_unit.subtitle = _join_text(current_unit.subtitle, text)
            _extend_unit(current_unit, block.page_idx)
            continue

        if block.block_type == "title":
            pending_lesson_title = False
            if text in set(profile.sidebar_titles):
                current_sidebar = Sidebar(title=text, page_idx=block.page_idx)
                if current_section is not None:
                    current_section.sidebars.append(current_sidebar)
                elif current_lesson is not None:
                    current_lesson.sidebars.append(current_sidebar)
                continue

            if current_lesson is None:
                continue
            current_section = TextbookSection(title=text, page_idx=block.page_idx)
            current_lesson.sections.append(current_section)
            current_sidebar = None
            _extend_lesson(current_lesson, block.page_idx)
            if current_unit is not None:
                _extend_unit(current_unit, block.page_idx)
            continue

        if current_sidebar is not None and _looks_like_main_text_after_sidebar(block, current_sidebar, profile):
            current_sidebar = None

        if current_sidebar is not None:
            current_sidebar.text = _join_text(current_sidebar.text, text)
        elif current_section is not None:
            current_section.text = _join_text(current_section.text, text)
        elif current_lesson is not None:
            current_lesson.intro_text = _join_text(current_lesson.intro_text, text)

        if current_lesson is not None:
            _extend_lesson(current_lesson, block.page_idx)
        if current_unit is not None:
            _extend_unit(current_unit, block.page_idx)

    return index


def lesson_source_payload(lesson: Lesson, profile: BookProfile | None = None) -> dict[str, object]:
    """Return compact source data suitable for an LLM prompt."""
    profile = profile or default_book_profile()
    related_titles = set(profile.related_history_titles)
    question_titles = set(profile.question_titles)
    return {
        "lesson_number": lesson.number,
        "lesson_title": lesson.title,
        "intro_text": lesson.intro_text,
        "sections": [
            {
                "title": section.title,
                "text": section.text,
                "related_history": [
                    {
                        "title": sidebar.title,
                        "text": sidebar.text,
                        "images": [_image_payload(image) for image in sidebar.images],
                    }
                    for sidebar in section.sidebars
                    if sidebar.title in related_titles
                ],
                "question_thinking": [
                    {"question": sidebar.text}
                    for sidebar in section.sidebars
                    if sidebar.title in question_titles
                ],
                "materials": [
                    {"title": sidebar.title, "text": sidebar.text}
                    for sidebar in section.sidebars
                    if sidebar.title not in related_titles | question_titles
                ],
                "images": [_image_payload(image) for image in section.images],
            }
            for section in lesson.sections
        ],
        "lesson_sidebars": [
            {
                "title": sidebar.title,
                "text": sidebar.text,
                "images": [_image_payload(image) for image in sidebar.images],
            }
            for sidebar in lesson.sidebars
        ],
        "lesson_images": [_image_payload(image) for image in lesson.images],
    }


def _image_payload(image: ImageRef) -> dict[str, object]:
    return {
        "path": image.path,
        "caption": image.caption,
        "page_idx": image.page_idx,
        "exists": image.exists,
    }


def _is_body_start(block: DocumentBlock, text: str, profile: BookProfile) -> bool:
    return block.page_idx > 4 and _matches_any(profile.unit_patterns, text)


def _is_ignored_title(block: DocumentBlock, text: str) -> bool:
    return block.block_type == "title" and text in NOISE_TITLES


def _looks_like_main_text_after_sidebar(
    block: DocumentBlock,
    sidebar: Sidebar,
    profile: BookProfile,
) -> bool:
    """Detect main-column text that resumes after a sidebar at a page break."""
    if not profile.enable_sidebar_bbox_resume:
        return False
    if sidebar.page_idx is None or block.page_idx <= sidebar.page_idx:
        return False
    if not block.bbox:
        return False
    left = float(block.bbox[0])
    return left < profile.sidebar_resume_left_threshold


def _image_ref(input_dir: Path, block: DocumentBlock) -> ImageRef:
    assert block.image_path is not None
    resolved = input_dir / block.image_path
    return ImageRef(
        path=block.image_path,
        caption=" ".join(block.captions).strip(),
        page_idx=block.page_idx,
        bbox=block.bbox,
        exists=resolved.exists(),
    )


def _extend_unit(unit: Unit, page_idx: int) -> None:
    unit.end_page = page_idx if unit.end_page is None else max(unit.end_page, page_idx)


def _extend_lesson(lesson: Lesson, page_idx: int) -> None:
    lesson.end_page = page_idx if lesson.end_page is None else max(lesson.end_page, page_idx)


def _join_text(existing: str, new_text: str) -> str:
    if not existing:
        return new_text.strip()
    if not new_text:
        return existing
    return f"{existing}\n{new_text.strip()}"


def _clean_book_title(title: str, fallback: str) -> str:
    return title or fallback


def _matches_any(patterns: list[str], text: str) -> bool:
    return any(re.match(pattern, text) for pattern in patterns)


def _match_lesson(profile: BookProfile, text: str) -> tuple[int | None, str] | None:
    for pattern in profile.lesson_patterns:
        match = re.match(pattern, text)
        if not match:
            continue
        raw_number = match.group(1) if match.lastindex and match.lastindex >= 1 else ""
        title = match.group(2).strip() if match.lastindex and match.lastindex >= 2 else ""
        return (_parse_lesson_number(raw_number), title)
    return None


def _parse_lesson_number(raw: str) -> int | None:
    raw = raw.strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return _chinese_number_to_int(raw)


def _chinese_number_to_int(raw: str) -> int | None:
    digits = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
    if raw == "十":
        return 10
    if raw.startswith("十") and len(raw) == 2:
        return 10 + digits.get(raw[1], 0)
    if raw.endswith("十") and len(raw) == 2:
        return digits.get(raw[0], 0) * 10
    if "十" in raw and len(raw) == 3:
        return digits.get(raw[0], 0) * 10 + digits.get(raw[2], 0)
    return digits.get(raw)
