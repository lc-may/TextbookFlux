"""LLM-based event extraction from structured textbook sections."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any

from .llm_client import LLMClient
from .models import HistoricalEvent, Section, SourceRef
from .structure import lesson_sections


LOGGER = logging.getLogger(__name__)
AUXILIARY_SECTION_TITLES = {"问题思考", "相关史事", "材料研读", "知识拓展", "课后活动", "活动课"}


@dataclass(frozen=True)
class SourceChunk:
    chunk_id: str
    book_title: str
    section_title: str
    page_start: int | None
    page_end: int | None
    text: str


def extract_events_with_llm(
    llm_client: LLMClient,
    outline: Section,
    system_prompt: str,
    max_chars_per_chunk: int = 120_000,
) -> list[HistoricalEvent]:
    """Ask an LLM to extract events from full lesson/section text chunks."""

    chunks = _source_chunks(outline, max_chars_per_chunk=max_chars_per_chunk)
    LOGGER.info("Starting LLM event extraction with %d source chunk(s).", len(chunks))
    events_by_key: dict[str, HistoricalEvent] = {}
    for index, chunk in enumerate(chunks, start=1):
        started_at = time.monotonic()
        payload = _event_extraction_payload(chunk)
        result = llm_client.chat_json(system_prompt, json.dumps(payload, ensure_ascii=False, indent=2))
        returned_events = result.get("events", [])
        if not isinstance(returned_events, list):
            returned_events = []
        accepted = 0
        for raw_event in returned_events:
            if not isinstance(raw_event, dict):
                continue
            event = _event_from_raw(raw_event, chunk)
            if event is None:
                continue
            key = _dedupe_key(event)
            existing = events_by_key.get(key)
            if existing is None:
                events_by_key[key] = event
            else:
                _merge_source_refs(existing, event.source_refs)
            accepted += 1
        LOGGER.info(
            "LLM event extraction chunk %d/%d finished in %.1fs: %d returned, %d accepted.",
            index,
            len(chunks),
            time.monotonic() - started_at,
            len(returned_events),
            accepted,
        )

    events = list(events_by_key.values())
    for event_index, event in enumerate(events, start=1):
        event.id = _event_id(_dedupe_key(event), event_index)
    return events


def _source_chunks(outline: Section, max_chars_per_chunk: int) -> list[SourceChunk]:
    safe_limit = max(2_000, max_chars_per_chunk)
    chunks: list[SourceChunk] = []
    for lesson in lesson_sections(outline):
        if _is_auxiliary_title(lesson.title):
            continue
        lesson_text = lesson.text()
        if not lesson_text:
            continue
        if len(lesson_text) <= safe_limit:
            chunks.append(_chunk_from_section(outline.title, lesson, lesson_text, len(chunks) + 1))
            continue
        section_chunks = _split_large_lesson(outline.title, lesson, safe_limit, len(chunks) + 1)
        chunks.extend(section_chunks)
    return chunks


def _split_large_lesson(
    book_title: str,
    lesson: Section,
    max_chars_per_chunk: int,
    start_index: int,
) -> list[SourceChunk]:
    chunks: list[SourceChunk] = []
    for child in lesson.children:
        if _is_auxiliary_title(child.title):
            continue
        text = child.text()
        if text:
            chunks.extend(
                _split_text_chunk(
                    book_title=book_title,
                    section_title=f"{lesson.title} / {child.title}",
                    page_start=child.start_page or lesson.start_page,
                    page_end=child.end_page or lesson.end_page,
                    text=text,
                    max_chars_per_chunk=max_chars_per_chunk,
                    start_index=start_index + len(chunks),
                )
            )
    if chunks:
        return chunks
    return _split_text_chunk(
        book_title=book_title,
        section_title=lesson.title,
        page_start=lesson.start_page,
        page_end=lesson.end_page,
        text=lesson.text(),
        max_chars_per_chunk=max_chars_per_chunk,
        start_index=start_index,
    )


def _split_text_chunk(
    book_title: str,
    section_title: str,
    page_start: int | None,
    page_end: int | None,
    text: str,
    max_chars_per_chunk: int,
    start_index: int,
) -> list[SourceChunk]:
    chunks: list[SourceChunk] = []
    current: list[str] = []
    current_len = 0
    parts = re.split(r"(?<=[。？！；])", text)
    for part in parts:
        sentence = " ".join(part.split())
        if not sentence:
            continue
        if current and current_len + len(sentence) > max_chars_per_chunk:
            chunks.append(
                _chunk_from_text(
                    book_title,
                    section_title,
                    page_start,
                    page_end,
                    "\n".join(current),
                    start_index + len(chunks),
                )
            )
            current = []
            current_len = 0
        current.append(sentence)
        current_len += len(sentence)
    if current:
        chunks.append(
            _chunk_from_text(
                book_title,
                section_title,
                page_start,
                page_end,
                "\n".join(current),
                start_index + len(chunks),
            )
        )
    return chunks


def _chunk_from_section(book_title: str, section: Section, text: str, index: int) -> SourceChunk:
    return _chunk_from_text(
        book_title=book_title,
        section_title=section.title,
        page_start=section.start_page,
        page_end=section.end_page,
        text=text,
        index=index,
    )


def _chunk_from_text(
    book_title: str,
    section_title: str,
    page_start: int | None,
    page_end: int | None,
    text: str,
    index: int,
) -> SourceChunk:
    return SourceChunk(
        chunk_id=f"chunk_{index:03d}",
        book_title=book_title,
        section_title=section_title,
        page_start=page_start,
        page_end=page_end,
        text=text,
    )


def _event_extraction_payload(chunk: SourceChunk) -> dict[str, Any]:
    return {
        "instruction": (
            "请基于 source.text 的完整教材资料抽取历史事件。不要依赖预设关键词，"
            "必须根据文本语义判断哪些是历史事件。每个事件必须有原文证据 quote。"
            "重要性必须依据教材本身的详尽程度判断：important 表示教材多角度展开或承担主线，"
            "general 表示明确事件但篇幅较少，related 表示主要作为重要事件的背景、结果、例证或前后关联。"
            "全书范围内 important 可接近 50%，但这是软目标，不能为了比例强行调整。"
            "不要新增 source.text 中没有依据的事件。必须输出 JSON，格式必须与 output_json_example 一致。"
        ),
        "output_json_example": {
            "events": [
                {
                    "title": "事件标题",
                    "time_label": "公元前221年",
                    "importance": "important",
                    "importance_reason": "教材用多个段落说明原因、过程和影响。",
                    "basic_description": "教材内的基本描述。",
                    "model_expansion": "可选，基于模型自身知识的简短补充。",
                    "people": ["人物"],
                    "places": ["地点"],
                    "keywords": ["关键词"],
                    "source_refs": [
                        {
                            "section_title": "章节标题",
                            "page_idx": 10,
                            "quote": "教材原文证据",
                        }
                    ],
                }
            ]
        },
        "source": {
            "chunk_id": chunk.chunk_id,
            "book_title": chunk.book_title,
            "section_title": chunk.section_title,
            "page_start": chunk.page_start,
            "page_end": chunk.page_end,
            "text": chunk.text,
        },
    }


def _event_from_raw(raw: dict[str, Any], chunk: SourceChunk) -> HistoricalEvent | None:
    title = str(raw.get("title") or "").strip()
    if not title:
        return None
    source_refs = _source_refs_from_raw(raw.get("source_refs"), chunk)
    if not source_refs:
        return None
    time_label = str(raw.get("time_label") or "时间未明确").strip() or "时间未明确"
    basic_description = str(raw.get("basic_description") or source_refs[0].quote).strip()
    event = HistoricalEvent(
        id="",
        title=title,
        time_label=time_label,
        sort_key=_sort_key(time_label),
        section_title=str(raw.get("section_title") or chunk.section_title).strip() or chunk.section_title,
        importance=str(raw.get("importance") or "general").strip(),
        importance_reason=str(raw.get("importance_reason") or "").strip(),
        basic_description=basic_description,
        model_expansion=str(raw.get("model_expansion") or "").strip(),
        people=_string_list(raw.get("people")),
        places=_string_list(raw.get("places")),
        keywords=_string_list(raw.get("keywords")),
        source_refs=source_refs,
    )
    return event


def _source_refs_from_raw(value: Any, chunk: SourceChunk) -> list[SourceRef]:
    if not isinstance(value, list):
        return []
    refs: list[SourceRef] = []
    for raw_ref in value:
        if not isinstance(raw_ref, dict):
            continue
        quote = str(raw_ref.get("quote") or "").strip()
        if not quote:
            continue
        refs.append(
            SourceRef(
                section_title=str(raw_ref.get("section_title") or chunk.section_title).strip()
                or chunk.section_title,
                page_idx=_page_idx(raw_ref.get("page_idx"), chunk.page_start),
                quote=quote[:300],
            )
        )
    return refs


def _page_idx(value: Any, default: int | None) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return default


def _merge_source_refs(event: HistoricalEvent, refs: list[SourceRef]) -> None:
    seen = {(ref.section_title, ref.page_idx, ref.quote) for ref in event.source_refs}
    for ref in refs:
        key = (ref.section_title, ref.page_idx, ref.quote)
        if key not in seen:
            event.source_refs.append(ref)
            seen.add(key)


def _dedupe_key(event: HistoricalEvent) -> str:
    return f"{event.section_title}:{event.title}:{event.time_label}"


def _event_id(key: str, index: int) -> str:
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]
    return f"event_{index:03d}_{digest}"


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _sort_key(time_label: str) -> int | None:
    if not time_label:
        return None
    if "距今" in time_label:
        match = re.search(r"(\d+)(万)?年", time_label)
        if not match:
            return None
        value = int(match.group(1)) * (10000 if match.group(2) else 1)
        return -value
    if "公元前" in time_label:
        match = re.search(r"公元前(\d+)", time_label)
        return -int(match.group(1)) if match else None
    if "世纪" in time_label:
        match = re.search(r"(\d+)世纪", time_label)
        if not match:
            return None
        midpoint = int(match.group(1)) * 100 - 50
        return -midpoint if "前" in time_label else midpoint
    match = re.search(r"(\d{3,4})年", time_label)
    if match:
        return int(match.group(1))
    dynasty_order = {
        "夏朝": -2070,
        "商朝": -1600,
        "西周": -1046,
        "东周": -770,
        "春秋": -770,
        "战国": -475,
        "秦朝": -221,
        "西汉": -202,
        "东汉": 25,
        "三国": 220,
        "西晋": 266,
        "东晋": 317,
        "南朝": 420,
        "北朝": 439,
        "北魏": 386,
    }
    return dynasty_order.get(time_label)


def _is_auxiliary_title(title: str) -> bool:
    compact = "".join(title.split())
    return any(auxiliary in compact for auxiliary in AUXILIARY_SECTION_TITLES)
