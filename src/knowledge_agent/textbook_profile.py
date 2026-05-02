"""Book profile loading, inference helpers, and merge rules."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .textbook_schema import BookProfile, ContentPlan, ContentPlanSection, TextbookIndex, to_plain_data


def default_book_profile() -> BookProfile:
    return BookProfile()


def load_profile_file(path: Path | None) -> BookProfile | None:
    if path is None or not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Book profile root must be an object: {path}")
    return book_profile_from_dict(data)


def book_profile_from_dict(data: dict[str, Any]) -> BookProfile:
    profile = BookProfile()
    for key in profile.__dataclass_fields__:
        if key in data:
            setattr(profile, key, _coerce_profile_value(key, data[key], getattr(profile, key)))
    return profile


def content_plan_from_dict(data: dict[str, Any], fallback: BookProfile) -> ContentPlan:
    raw_sections = data.get("sections", [])
    sections: list[ContentPlanSection] = []
    if isinstance(raw_sections, list):
        for raw in raw_sections:
            if not isinstance(raw, dict):
                continue
            title = _compact_text(str(raw.get("title") or ""))
            if not title:
                continue
            sections.append(
                ContentPlanSection(
                    title=title,
                    source_units=_string_list(raw.get("source_units")),
                    source_lessons=_string_list(raw.get("source_lessons")),
                    why_grouped=str(raw.get("why_grouped") or "").strip(),
                    importance_focus=str(raw.get("importance_focus") or "").strip(),
                    suggested_slide_count=_positive_int(raw.get("suggested_slide_count"), 2),
                )
            )
    return ContentPlan(
        topic=str(data.get("topic") or _default_topic(fallback)).strip(),
        audience=str(data.get("audience") or fallback.audience).strip(),
        duration=str(data.get("duration") or fallback.duration).strip(),
        sections=sections,
    )


def merge_book_profiles(*profiles: BookProfile | None) -> BookProfile:
    """Merge profiles from low to high priority."""
    result = default_book_profile()
    for profile in profiles:
        if profile is None:
            continue
        for key in result.__dataclass_fields__:
            value = getattr(profile, key)
            if isinstance(value, list):
                if value:
                    setattr(result, key, list(value))
            elif isinstance(value, bool):
                setattr(result, key, value)
            elif isinstance(value, (int, float)):
                if value is not None:
                    setattr(result, key, value)
            elif value:
                setattr(result, key, value)
    if not result.short_title:
        result.short_title = _short_title(result.book_title)
    if not result.basename:
        result.basename = _safe_basename(result.short_title or result.book_title or "历史教材")
    return result


def cli_profile_overrides(
    *,
    book_title: str | None = None,
    topic: str | None = None,
    audience: str | None = None,
    duration: str | None = None,
    exam_goal: str | None = None,
    basename: str | None = None,
) -> BookProfile | None:
    if not any([book_title, topic, audience, duration, exam_goal, basename]):
        return None
    profile = BookProfile()
    if book_title:
        profile.book_title = book_title
        profile.short_title = _short_title(book_title)
    if topic:
        profile.short_title = topic.replace("考点强化", "").strip("《》 ")
    if audience:
        profile.audience = audience
    if duration:
        profile.duration = duration
    if exam_goal:
        profile.exam_goal = exam_goal
    if basename:
        profile.basename = basename
    return profile


def heuristic_book_profile(index: TextbookIndex, fallback_name: str = "") -> BookProfile:
    source_title = index.title or ""
    if fallback_name and ("册" in fallback_name and "册" not in source_title):
        source_title = fallback_name
    title = _clean_title(source_title or fallback_name)
    short = _short_title(title)
    profile = BookProfile(
        book_title=title,
        short_title=short,
        basename=_safe_basename(short or fallback_name or "历史教材"),
    )
    for value in (title, short, fallback_name):
        if not value:
            continue
        grade = _search_first(value, [r"[七八九]年级", r"高[一二三]"])
        volume = _search_first(value, [r"[上下]册", r"必修[一二三四五六]?", r"选择性必修[一二三四五六]?"])
        if grade and not profile.grade:
            profile.grade = grade
        if volume and not profile.volume:
            profile.volume = volume
    return profile


def profile_summary_payload(index: TextbookIndex) -> dict[str, Any]:
    units = []
    sidebar_titles: set[str] = set()
    for unit in index.units:
        lessons = []
        for lesson in unit.lessons[:30]:
            lessons.append({"number": lesson.number, "title": lesson.title})
            for section in lesson.sections:
                for sidebar in section.sidebars:
                    sidebar_titles.add(sidebar.title)
        units.append({"title": unit.title, "subtitle": unit.subtitle, "lessons": lessons})
    return {
        "title": index.title,
        "source_dir": index.source_dir,
        "units": units,
        "observed_sidebar_titles": sorted(sidebar_titles),
    }


def content_plan_to_data(plan: ContentPlan) -> dict[str, Any]:
    return to_plain_data(plan)


def _coerce_profile_value(key: str, value: Any, default: Any) -> Any:
    if isinstance(default, list):
        return _string_list(value)
    if isinstance(default, bool):
        return bool(value)
    if isinstance(default, float):
        try:
            return float(value)
        except (TypeError, ValueError):
            return default
    return "" if value is None else str(value).strip()


def _string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _positive_int(value: Any, default: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def _default_topic(profile: BookProfile) -> str:
    title = profile.short_title or profile.book_title or "历史教材"
    return f"{title}考点强化"


def _short_title(title: str) -> str:
    title = title.replace("义务教育教科书", "").replace("教科书", "")
    title = re.sub(r"\s+", "", title)
    title = title.strip("·：: ")
    return title or ""


def _safe_basename(value: str) -> str:
    cleaned = re.sub(r"[\\/:*?\"<>|]+", "_", value).strip(" _")
    return cleaned or "历史教材"


def _clean_title(title: str) -> str:
    return _compact_text(title)


def _compact_text(value: str) -> str:
    return " ".join(value.split()).strip()


def _search_first(value: str, patterns: list[str]) -> str:
    for pattern in patterns:
        match = re.search(pattern, value)
        if match:
            return match.group(0)
    return ""
