"""Generate knowledge JSON, podcast text, and PPT outline from a textbook index."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .history_content_prompts import (
    SYSTEM_PROMPT,
    book_profile_prompt,
    content_plan_prompt,
    knowledge_lesson_prompt,
    podcast_prompt,
    ppt_outline_prompt,
)
from .llm_client import LLMClient, LLMError
from .podcast_writer import validate_podcast_script
from .textbook_parser import lesson_source_payload
from .textbook_profile import (
    book_profile_from_dict,
    content_plan_from_dict,
    content_plan_to_data,
    heuristic_book_profile,
    merge_book_profiles,
    profile_summary_payload,
)
from .textbook_schema import BookProfile, ContentPlan, ContentPlanSection, Lesson, TextbookIndex, to_plain_data


LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class HistoryContentClients:
    profile: LLMClient | None = None
    knowledge: LLMClient | None = None
    content_plan: LLMClient | None = None
    podcast: LLMClient | None = None
    ppt: LLMClient | None = None


def infer_book_profile(
    index: TextbookIndex,
    *,
    client: LLMClient | None,
    dry_run: bool = False,
    fallback_name: str = "",
) -> BookProfile:
    heuristic = heuristic_book_profile(index, fallback_name=fallback_name)
    if dry_run or client is None:
        return heuristic
    result = client.chat_json(SYSTEM_PROMPT, book_profile_prompt(profile_summary_payload(index)))
    return merge_book_profiles(heuristic, book_profile_from_dict(result))


def generate_knowledge_json(
    index: TextbookIndex,
    *,
    client: LLMClient | None,
    profile: BookProfile | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Generate the main structured JSON from a parsed textbook index."""
    profile = profile or heuristic_book_profile(index)
    result: dict[str, Any] = {
        "title": profile.book_title or index.title,
        "source_dir": index.source_dir,
        "book_profile": to_plain_data(profile),
        "generation_note": (
            "由 MinerU 教材结构化数据生成。重大事件和答案经过模型归纳。"
            if not dry_run and client is not None
            else "dry-run: 仅由规则生成骨架，未调用模型。"
        ),
        "units": [],
        "question_thinking_summary": [],
    }

    for unit in index.units:
        unit_payload = {
            "title": unit.title,
            "subtitle": unit.subtitle,
            "lessons": [],
        }
        for lesson in unit.lessons:
            LOGGER.info("Generating knowledge JSON for lesson %s %s.", lesson.number, lesson.title)
            lesson_payload = (
                _dry_run_lesson_knowledge(lesson, profile)
                if dry_run or client is None
                else _llm_lesson_knowledge(client, unit.title, unit.subtitle, lesson, profile)
            )
            lesson_payload.setdefault("lesson_number", lesson.number)
            lesson_payload.setdefault("lesson_title", lesson.title)
            unit_payload["lessons"].append(lesson_payload)

            for item in lesson_payload.get("question_thinking", []):
                if isinstance(item, dict):
                    result["question_thinking_summary"].append(
                        {
                            "unit": _unit_label(unit.title, unit.subtitle),
                            "lesson": _lesson_label(lesson),
                            **item,
                        }
                    )
        result["units"].append(unit_payload)

    return result


def generate_podcast_text(
    knowledge_json: dict[str, Any],
    *,
    client: LLMClient | None,
    dry_run: bool = False,
    content_plan: ContentPlan | None = None,
    topic: str | None = None,
    audience: str | None = None,
    duration: str | None = None,
) -> str:
    content_plan = content_plan or _dry_run_content_plan(knowledge_json, _profile_from_knowledge(knowledge_json))
    topic = topic or content_plan.topic
    audience = audience or content_plan.audience
    duration = duration or content_plan.duration
    if dry_run or client is None:
        return _dry_run_podcast(
            knowledge_json,
            topic=topic,
            audience=audience,
            duration=duration,
            content_plan=content_plan,
        )

    prompt = podcast_prompt(
        knowledge_json,
        topic=topic,
        audience=audience,
        duration=duration,
        content_plan=content_plan_to_data(content_plan),
    )
    script = client.chat_text(SYSTEM_PROMPT, prompt)
    errors = validate_podcast_script(script)
    if not errors:
        return script

    LOGGER.warning("Podcast format validation failed; requesting repair: %s", "; ".join(errors))
    repair_prompt = (
        f"{prompt}\n\n"
        "上一次播客稿不符合格式，请只返回修正后的最终播客稿。\n"
        f"格式错误：{'; '.join(errors)}\n"
        f"上一次输出：\n{script}"
    )
    repaired = client.chat_text(SYSTEM_PROMPT, repair_prompt)
    final_errors = validate_podcast_script(repaired)
    if final_errors:
        raise LLMError("Podcast script still fails validation: " + "; ".join(final_errors))
    return repaired


def generate_ppt_outline(
    knowledge_json: dict[str, Any],
    *,
    client: LLMClient | None,
    dry_run: bool = False,
    slide_count: str = "25-35 页",
    podcast_sections: list[str] | None = None,
) -> dict[str, Any]:
    podcast_sections = podcast_sections or []
    if dry_run or client is None:
        return _dry_run_ppt_outline(knowledge_json, podcast_sections=podcast_sections)

    prompt = ppt_outline_prompt(
        knowledge_json,
        slide_count=slide_count,
        podcast_sections=podcast_sections,
    )
    outline = client.chat_json(SYSTEM_PROMPT, prompt)
    slides = outline.get("slides")
    if not isinstance(slides, list) or not slides:
        raise LLMError("PPT outline JSON must contain a non-empty 'slides' list.")
    _validate_ppt_sections(slides, podcast_sections)
    return outline


def generate_content_plan(
    knowledge_json: dict[str, Any],
    *,
    profile: BookProfile,
    client: LLMClient | None,
    dry_run: bool = False,
) -> ContentPlan:
    if dry_run or client is None:
        return _dry_run_content_plan(knowledge_json, profile)
    result = client.chat_json(
        SYSTEM_PROMPT,
        content_plan_prompt(knowledge_json, to_plain_data(profile)),
    )
    plan = content_plan_from_dict(result, profile)
    if not plan.sections:
        return _dry_run_content_plan(knowledge_json, profile)
    return plan


def write_json(data: dict[str, Any], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _llm_lesson_knowledge(
    client: LLMClient,
    unit_title: str,
    unit_subtitle: str,
    lesson: Lesson,
    profile: BookProfile,
) -> dict[str, Any]:
    prompt = knowledge_lesson_prompt(
        unit_title,
        unit_subtitle,
        lesson_source_payload(lesson, profile),
        book_context=to_plain_data(profile),
    )
    response = client.chat_json(SYSTEM_PROMPT, prompt)
    return {
        "lesson_number": lesson.number,
        "lesson_title": lesson.title,
        "major_events": _list_value(response.get("lesson_major_events")),
        "question_thinking": _list_value(response.get("question_thinking")),
    }


def _dry_run_lesson_knowledge(lesson: Lesson, profile: BookProfile) -> dict[str, Any]:
    related_titles = set(profile.related_history_titles)
    question_titles = set(profile.question_titles)
    major_events: list[dict[str, Any]] = []
    for section in lesson.sections:
        if not section.text.strip():
            continue
        related_history = [
            {
                "title": _first_sentence(sidebar.text, fallback=sidebar.title),
                "text": sidebar.text,
                "relation": "与本节主线内容相邻，可作为背景、例证或补充材料。",
            }
            for sidebar in section.sidebars
            if sidebar.title in related_titles and sidebar.text
        ]
        questions = [sidebar.text for sidebar in section.sidebars if sidebar.title in question_titles]
        major_events.append(
            {
                "title": section.title,
                "time": _guess_time(section.text),
                "place_or_scope": "",
                "summary": _first_sentence(section.text, limit=180, fallback=section.title),
                "source_text": _first_sentence(section.text, limit=240, fallback=""),
                "exam_points": [
                    f"掌握“{section.title}”的背景、内容和影响。",
                    "能用因果链说明它在本课中的历史作用。",
                ],
                "related_history": related_history,
                "cause_effect": {
                    "causes": [],
                    "effects": [],
                    "links": [],
                },
                "images": [
                    {
                        "path": image.path,
                        "caption": image.caption,
                        "why_relevant": "与本节内容相邻，可作为讲解配图候选。",
                    }
                    for image in section.images[:2]
                    if image.exists
                ],
                "question_refs": questions,
            }
        )

    question_thinking = [
        {
            "question": sidebar.text,
            "answer": "请结合本课正文，从背景、措施或影响三个角度作答；正式运行时由模型生成完整答案。",
            "exam_hint": "注意把问题放回本课主线知识点中理解。",
        }
        for section in lesson.sections
        for sidebar in section.sidebars
        if sidebar.title in question_titles and sidebar.text
    ]

    return {
        "lesson_number": lesson.number,
        "lesson_title": lesson.title,
        "major_events": major_events,
        "question_thinking": question_thinking,
    }


def _dry_run_podcast(
    knowledge_json: dict[str, Any],
    *,
    topic: str,
    audience: str,
    duration: str,
    content_plan: ContentPlan,
) -> str:
    sections = [_compact_text(section.title) for section in content_plan.sections] or ["总复习：主线、因果链和高频考点"]
    lines = [
        f"《{topic}》 · 播客讲解稿",
        f"适合《{audience}》收听 · 总时长约《{duration}》",
        "═══════════════════════════════════════════════════════",
        "",
        "【开场】",
        "",
        f"主持人：今天我们用考点强化的方式串起{knowledge_json.get('title', '这本教材')}。",
        "嘉宾：这是一份 dry-run 稿，正式运行时会由模型根据结构化 JSON 展开完整讲解。",
    ]
    for index, section in enumerate(sections, start=1):
        lines.extend(
            [
                "",
                "═══════════════════════════════════════════════════════",
                "",
                f"【第{_chinese_number(index)}部分：{section}】",
                "",
                f"主持人：这一部分我们关注{section}。",
                "嘉宾：请围绕重大事件、相关史事、因果影响和常考角度展开复习。",
            ]
        )
    lines.extend(
        [
            "",
            "═══════════════════════════════════════════════════════",
            "",
            "【结束语】",
            "",
            f"主持人：这次复习覆盖了{knowledge_json.get('title', '本册教材')}的主线内容。",
            "嘉宾：正式稿会补充更完整的问答、记忆线索和考点提醒。",
            "",
            "═══════════════════════════════════════════════════════",
            "【播客结束】",
        ]
    )
    return "\n".join(lines)


def _dry_run_ppt_outline(
    knowledge_json: dict[str, Any],
    *,
    podcast_sections: list[str] | None = None,
) -> dict[str, Any]:
    podcast_sections = podcast_sections or []
    slides: list[dict[str, Any]] = [
        {
            "section": "封面",
            "title": str(knowledge_json.get("title") or "历史教材考点强化"),
            "bullets": ["重大事件", "相关史事", "问题思考", "因果链与常考角度"],
            "exam_angle": "先建立时间线，再看制度、民族关系、经济文化和统一国家发展。",
            "images": [],
        }
    ]
    if podcast_sections:
        for section in podcast_sections:
            slides.append(
                {
                    "section": section,
                    "title": section,
                    "bullets": ["正式运行时由模型根据同一份知识 JSON 生成本章节 PPT 要点。"],
                    "exam_angle": "本页章节名来自 podcast 实际章节，保证 PPTX 与播客文本对齐。",
                    "images": [],
                }
            )
        return {"slides": slides}

    for unit in _list_value(knowledge_json.get("units")):
        if not isinstance(unit, dict):
            continue
        lessons = _list_value(unit.get("lessons"))
        bullets = [
            str(lesson.get("lesson_title") or "")
            for lesson in lessons
            if isinstance(lesson, dict) and lesson.get("lesson_title")
        ][:5]
        slides.append(
            {
                "section": str(unit.get("subtitle") or unit.get("title") or "单元复习"),
                "title": str(unit.get("subtitle") or unit.get("title") or "单元复习"),
                "bullets": bullets or ["正式运行时由模型生成本单元考点。"],
                "exam_angle": "关注本单元重大事件之间的因果联系。",
                "images": [],
            }
        )
    slides.append(
        {
            "section": "总复习：时间线、因果链和高频考点",
            "title": "总复习：高频考点回扣",
            "bullets": ["按朝代顺序记忆", "按原因、过程、影响组织答案", "相关史事用于补充论据"],
            "exam_angle": "选择题重识记，材料题重因果和影响。",
            "images": [],
        }
    )
    return {"slides": slides}


def _dry_run_content_plan(knowledge_json: dict[str, Any], profile: BookProfile) -> ContentPlan:
    sections: list[ContentPlanSection] = []
    for unit in _list_value(knowledge_json.get("units")):
        if not isinstance(unit, dict):
            continue
        title = _compact_text(str(unit.get("subtitle") or unit.get("title") or ""))
        if not title:
            continue
        lessons = [
            str(lesson.get("lesson_title") or "").strip()
            for lesson in _list_value(unit.get("lessons"))
            if isinstance(lesson, dict) and lesson.get("lesson_title")
        ]
        sections.append(
            ContentPlanSection(
                title=title,
                source_units=[str(unit.get("title") or title)],
                source_lessons=lessons,
                why_grouped="dry-run: 按教材单元自动生成章节。",
                importance_focus="本单元重大事件、相关史事和因果链。",
                suggested_slide_count=max(2, min(5, len(lessons) or 2)),
            )
        )
    sections.append(
        ContentPlanSection(
            title="总复习：主线、因果链和高频考点",
            why_grouped="用于回扣全书主线。",
            importance_focus="时间线、因果关系、常考角度。",
            suggested_slide_count=3,
        )
    )
    topic_base = profile.short_title or profile.book_title or str(knowledge_json.get("title") or "历史教材")
    return ContentPlan(
        topic=f"{topic_base}考点强化",
        audience=profile.audience,
        duration=profile.duration,
        sections=sections,
    )


def _profile_from_knowledge(knowledge_json: dict[str, Any]) -> BookProfile:
    raw = knowledge_json.get("book_profile")
    if isinstance(raw, dict):
        return BookProfile(**{key: value for key, value in raw.items() if key in BookProfile.__dataclass_fields__})
    return BookProfile(book_title=str(knowledge_json.get("title") or "历史教材"))


def _validate_ppt_sections(slides: list[Any], podcast_sections: list[str]) -> None:
    if not podcast_sections:
        return
    allowed = set(podcast_sections)
    covered: set[str] = set()
    invalid: list[str] = []
    for slide in slides:
        if not isinstance(slide, dict):
            continue
        section = str(slide.get("section") or "").strip()
        if section in allowed:
            covered.add(section)
        elif section and section not in {"封面", "总览", "目录"}:
            invalid.append(section)
    if invalid:
        raise LLMError("PPT outline contains sections not found in podcast: " + ", ".join(invalid))
    missing = [section for section in podcast_sections if section not in covered]
    if missing:
        raise LLMError("PPT outline missed podcast sections: " + ", ".join(missing))


def _unit_label(unit_title: str, unit_subtitle: str) -> str:
    return f"{unit_title} {unit_subtitle}".strip()


def _lesson_label(lesson: Lesson) -> str:
    prefix = f"第{lesson.number}课 " if lesson.number is not None else ""
    return f"{prefix}{lesson.title}".strip()


def _list_value(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _first_sentence(text: str, *, limit: int = 120, fallback: str = "") -> str:
    stripped = " ".join(text.split())
    if not stripped:
        return fallback
    for delimiter in ("。", "？", "！"):
        pos = stripped.find(delimiter)
        if 0 < pos + 1 <= limit:
            return stripped[: pos + 1]
    return stripped[:limit]


def _compact_text(value: str) -> str:
    return " ".join(value.split()).strip()


def _guess_time(text: str) -> str:
    import re

    match = re.search(r"(公元前)?\d{2,4}\s*年", text)
    return match.group(0).replace(" ", "") if match else ""


def _chinese_number(value: int) -> str:
    numbers = {
        1: "一",
        2: "二",
        3: "三",
        4: "四",
        5: "五",
        6: "六",
        7: "七",
        8: "八",
        9: "九",
        10: "十",
    }
    if value in numbers:
        return numbers[value]
    if 10 < value < 20:
        return f"十{numbers[value - 10]}"
    if value % 10 == 0 and value // 10 in numbers:
        return f"{numbers[value // 10]}十"
    if value < 100 and value // 10 in numbers and value % 10 in numbers:
        return f"{numbers[value // 10]}十{numbers[value % 10]}"
    return str(value)


def index_to_json_data(index: TextbookIndex) -> dict[str, Any]:
    return to_plain_data(index)
