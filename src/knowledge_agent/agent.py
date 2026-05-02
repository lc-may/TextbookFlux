"""Orchestration for textbook knowledge extraction."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .event_extractor import extract_event_candidates, sort_events
from .llm_event_extractor import extract_events_with_llm
from .llm_client import LLMClient, LLMError
from .loader import load_textbook
from .models import CausalLink, HistoricalEvent, MindmapNode, ReportData, Section
from .structure import build_outline


SYSTEM_PROMPT = """你是严谨的中国古代史教材知识整理助手。
只能基于用户提供的教材片段和你自身已有知识进行补充，不要联网，不要声称引用外部资料。
必须保留原有事件 id。输出必须是合法 JSON，不要输出 Markdown。"""
LOGGER = logging.getLogger(__name__)
AUXILIARY_SECTION_TITLES = {"问题思考", "相关史事", "材料研读", "知识拓展", "课后活动", "活动课"}
IMPORTANT_EVENT_LEVELS = {"important", "very_major", "major"}
CAUSAL_RELATION_TYPES = {"direct_cause", "consequence", "long_term_impact"}
CAUSAL_EVIDENCE_TYPES = {"explicit_text", "certain_historical_knowledge"}


@dataclass(frozen=True)
class AgentLLMClients:
    extraction: LLMClient
    event_expansion: LLMClient
    importance_calibration: LLMClient
    causality: LLMClient
    mindmap: LLMClient


def build_report(
    input_dir: Path,
    llm_client: LLMClient | AgentLLMClients | None,
    max_events_per_chunk: int = 24,
    max_chars_per_chunk: int = 120_000,
) -> ReportData:
    LOGGER.info("Loading MinerU output from %s.", input_dir)
    document = load_textbook(input_dir)
    LOGGER.info("Loaded %d content block(s).", len(document.blocks))
    outline = build_outline(document)
    clients = _stage_clients(llm_client)

    if clients is not None:
        try:
            events = extract_events_with_llm(
                clients.extraction,
                outline,
                SYSTEM_PROMPT,
                max_chars_per_chunk=max_chars_per_chunk,
            )
        except LLMError as exc:
            LOGGER.warning("LLM event extraction failed: %s. Falling back to rule-based extraction.", exc)
            events = _rule_based_events(outline)
    else:
        events = _rule_based_events(outline)

    events = sort_events([_normalize_event_importance(event) for event in events])
    LOGGER.info(
        "Extracted %d event candidate(s): %d important, %d general, %d related.",
        len(events),
        _count_events(events, "important"),
        _count_events(events, "general"),
        _count_events(events, "related"),
    )

    if clients is not None and events:
        events = _enhance_events(
            clients.event_expansion,
            events,
            max_events_per_chunk=max_events_per_chunk,
        )
        events = _calibrate_event_importance(clients.importance_calibration, events)
        causal_links = _generate_causal_links(clients.causality, events)
    else:
        LOGGER.info("Skipping LLM enhancement; using heuristic causal links.")
        causal_links = _heuristic_causal_links(events)

    if clients is not None:
        mindmap = _optimize_mindmap(clients.mindmap, document.title, outline, events, causal_links)
    else:
        LOGGER.info("Building fallback Mermaid mindmap.")
        mindmap = _build_mindmap(document.title, outline, events)
    return ReportData(
        title=document.title,
        outline=outline,
        events=events,
        causal_links=causal_links,
        mindmap=mindmap,
    )


def _enhance_events(
    llm_client: LLMClient,
    events: list[HistoricalEvent],
    max_events_per_chunk: int,
) -> list[HistoricalEvent]:
    updated_by_id: dict[str, dict[str, Any]] = {}
    chunks = _chunks(events, max_events_per_chunk)
    total_chunks = len(chunks)
    total_events = len(events)
    LOGGER.info(
        "Starting LLM event enhancement: %d event(s) in %d batch(es), batch size %d.",
        total_events,
        total_chunks,
        max_events_per_chunk,
    )
    for batch_index, chunk in enumerate(chunks, start=1):
        first_event = chunk[0]
        last_event = chunk[-1]
        start_offset = (batch_index - 1) * max(1, max_events_per_chunk) + 1
        end_offset = start_offset + len(chunk) - 1
        LOGGER.info(
            "LLM event batch %d/%d started: events %d-%d/%d, %s -> %s.",
            batch_index,
            total_chunks,
            start_offset,
            end_offset,
            total_events,
            first_event.id,
            last_event.id,
        )
        started_at = time.monotonic()
        payload = {
            "instruction": (
                "补全这些历史事件的基础描述和扩展解释。"
                "不要删除事件，不要新增无来源事件，必须保留原有 id。"
                "importance 只能是 important、general、related。"
                "important 表示教材多角度展开或承担主线；general 表示明确事件但篇幅较少；"
                "related 表示主要作为重要事件的背景、结果、例证或前后关联。"
                "model_expansion 使用你自身知识补充，但不要引用外部资料。"
                "必须输出 JSON，格式必须与 output_json_example 一致。"
            ),
            "output_json_example": {
                "events": [
                    {
                        "id": "event_001_example",
                        "title": "事件标题",
                        "time_label": "公元前221年",
                        "importance": "important",
                        "importance_reason": "教材用多个段落说明原因、过程和影响。",
                        "basic_description": "教材内的基本描述。",
                        "model_expansion": "基于大模型自身知识补充的解释。",
                        "people": ["人物"],
                        "places": ["地点"],
                        "keywords": ["关键词"],
                    }
                ]
            },
            "events": [_event_payload(event) for event in chunk],
        }
        result = llm_client.chat_json(
            SYSTEM_PROMPT,
            json.dumps(payload, ensure_ascii=False, indent=2),
        )
        returned_events = result.get("events", [])
        if not isinstance(returned_events, list):
            returned_events = []
        for raw_event in returned_events:
            if not isinstance(raw_event, dict):
                continue
            event_id = raw_event.get("id")
            if isinstance(event_id, str):
                updated_by_id[event_id] = raw_event
        LOGGER.info(
            "LLM event batch %d/%d finished in %.1fs: %d update(s) returned, %d total update(s) collected.",
            batch_index,
            total_chunks,
            time.monotonic() - started_at,
            len(returned_events),
            len(updated_by_id),
        )

    enhanced: list[HistoricalEvent] = []
    for event in events:
        raw = updated_by_id.get(event.id)
        enhanced.append(_normalize_event_importance(_apply_event_update(event, raw) if raw else event))
    return sort_events(enhanced)


def _calibrate_event_importance(
    llm_client: LLMClient,
    events: list[HistoricalEvent],
) -> list[HistoricalEvent]:
    LOGGER.info("LLM importance calibration started with %d event(s).", len(events))
    payload = {
        "instruction": (
            "请基于所有事件的教材描述和来源证据，进行全书级重要性校准。"
            "重要性必须依据教材本身的详尽程度，而不是预设关键词。"
            "important 表示教材多角度展开或承担主线；general 表示明确事件但篇幅较少；"
            "related 表示主要作为重要事件的背景、结果、例证或前后关联。"
            "全书范围内 important 可以接近 50%，但这是软目标，不能为了比例强行调整。"
            "只能修改已有 id 的 importance 和 importance_reason，不要新增、删除或改名事件。"
            "必须输出 JSON，格式必须与 output_json_example 一致。"
        ),
        "output_json_example": {
            "events": [
                {
                    "id": "event_001_example",
                    "importance": "important",
                    "importance_reason": "教材用较多篇幅说明原因、过程和历史影响。",
                }
            ]
        },
        "events": [
            {
                "id": event.id,
                "title": event.title,
                "time_label": event.time_label,
                "section_title": event.section_title,
                "importance": event.importance,
                "importance_reason": event.importance_reason,
                "basic_description": event.basic_description,
                "source_refs": [asdict(source_ref) for source_ref in event.source_refs],
            }
            for event in events
        ],
    }
    started_at = time.monotonic()
    result = llm_client.chat_json(SYSTEM_PROMPT, json.dumps(payload, ensure_ascii=False, indent=2))
    updates = result.get("events", [])
    if not isinstance(updates, list):
        updates = []
    event_by_id = {event.id: event for event in events}
    accepted = 0
    for raw in updates:
        if not isinstance(raw, dict):
            continue
        event = event_by_id.get(str(raw.get("id") or ""))
        if event is None:
            continue
        event.importance = _normalize_importance(str(raw.get("importance") or event.importance))
        reason = str(raw.get("importance_reason") or "").strip()
        if reason:
            event.importance_reason = reason
        accepted += 1
    LOGGER.info(
        "LLM importance calibration finished in %.1fs: %d update(s) accepted.",
        time.monotonic() - started_at,
        accepted,
    )
    return sort_events([_normalize_event_importance(event) for event in events])


def _generate_causal_links(llm_client: LLMClient, events: list[HistoricalEvent]) -> list[CausalLink]:
    important_events = [event for event in events if event.importance in {"important", "general", "major", "very_major"}]
    LOGGER.info(
        "LLM causal link generation started with %d candidate event(s).",
        len(important_events),
    )
    payload = {
        "instruction": (
            "只生成强因果关系。弱相关、时间先后、同章节并列、同朝代、宽泛背景关系一律不要输出。"
            "允许的强证据只有两类：教材原文明确说明 A 导致、推动、引发、促进或造成 B；"
            "或你基于通识历史知识能够 100% 确认 A 是 B 的直接原因、直接结果或长期影响。"
            "relation_type 只能是 direct_cause、consequence、long_term_impact。"
            "certainty 必须是 certain。evidence_type 只能是 explicit_text 或 certain_historical_knowledge。"
            "只使用列表中已有 id，不要虚构事件。没有强因果时返回空数组。"
            "必须输出 JSON，格式必须与 output_json_example 一致。"
        ),
        "output_json_example": {
            "causal_links": [
                {
                    "source_event_id": "event_001_example",
                    "target_event_id": "event_002_example",
                    "relation_type": "direct_cause",
                    "certainty": "certain",
                    "evidence_type": "explicit_text",
                    "evidence_quote": "教材原文证据",
                    "explanation": "说明为什么这是明确因果。",
                }
            ]
        },
        "events": [
            {
                "id": event.id,
                "title": event.title,
                "time_label": event.time_label,
                "section_title": event.section_title,
                "importance": event.importance,
                "description": event.basic_description,
                "source_refs": [asdict(source_ref) for source_ref in event.source_refs],
            }
            for event in important_events
        ],
    }
    started_at = time.monotonic()
    result = llm_client.chat_json(SYSTEM_PROMPT, json.dumps(payload, ensure_ascii=False, indent=2))
    event_ids = {event.id for event in events}
    links: list[CausalLink] = []
    for raw in result.get("causal_links", []):
        if not isinstance(raw, dict):
            continue
        source = raw.get("source_event_id")
        target = raw.get("target_event_id")
        relation_type = str(raw.get("relation_type") or "").strip()
        certainty = str(raw.get("certainty") or "").strip()
        evidence_type = str(raw.get("evidence_type") or "").strip()
        evidence_quote = str(raw.get("evidence_quote") or "").strip()
        explanation = str(raw.get("explanation") or "").strip()
        if (
            source in event_ids
            and target in event_ids
            and source != target
            and relation_type in CAUSAL_RELATION_TYPES
            and certainty == "certain"
            and evidence_type in CAUSAL_EVIDENCE_TYPES
            and explanation
            and (evidence_type == "certain_historical_knowledge" or evidence_quote)
        ):
            links.append(
                CausalLink(
                    source_event_id=source,
                    target_event_id=target,
                    relation_type=relation_type,
                    explanation=explanation,
                    certainty=certainty,
                    evidence_type=evidence_type,
                    evidence_quote=evidence_quote,
                )
            )
    LOGGER.info(
        "LLM causal link generation finished in %.1fs: %d link(s) accepted.",
        time.monotonic() - started_at,
        len(links),
    )
    if links:
        return links

    LOGGER.info("No valid LLM causal links returned; falling back to heuristic links.")
    return _heuristic_causal_links(events)


def _heuristic_causal_links(events: list[HistoricalEvent]) -> list[CausalLink]:
    LOGGER.info("Skipping heuristic causal links because weak inferred relations are not accepted.")
    return []


def _optimize_mindmap(
    llm_client: LLMClient,
    title: str,
    outline: Section,
    events: list[HistoricalEvent],
    causal_links: list[CausalLink],
) -> MindmapNode:
    important_events = [event for event in events if event.importance in IMPORTANT_EVENT_LEVELS]
    LOGGER.info(
        "LLM mindmap optimization started with %d important event(s) and %d causal link(s).",
        len(important_events),
        len(causal_links),
    )
    started_at = time.monotonic()
    payload = {
        "instruction": (
            "请根据教材章节、重大事件和因果关系，优化一棵用于 Mermaid mindmap 的知识关系树。"
            "不要把辅助栏目作为主节点，包括：问题思考、相关史事、材料研读、知识拓展、课后活动、活动课。"
            "主节点应该体现单元主题、历史发展主线、重大事件之间的内在联系。"
            "可以合并相近章节主题，但不要遗漏 important 事件。"
            "必须输出 JSON，格式必须与 output_json_example 一致。"
        ),
        "output_json_example": {
            "mindmap": {
                "title": "中国历史 七年级上册",
                "children": [
                    {
                        "title": "统一多民族国家的建立",
                        "children": [
                            {"title": "秦统一中国", "children": []},
                            {"title": "汉武帝巩固大一统", "children": []},
                        ],
                    }
                ],
            }
        },
        "outline": _outline_payload(outline),
        "important_events": [
            {
                "id": event.id,
                "title": event.title,
                "time_label": event.time_label,
                "section_title": event.section_title,
                "importance": event.importance,
                "importance_reason": event.importance_reason,
                "description": event.basic_description,
            }
            for event in important_events
        ],
        "causal_links": [
            {
                "source_event_id": link.source_event_id,
                "target_event_id": link.target_event_id,
                "relation_type": link.relation_type,
                "certainty": link.certainty,
                "evidence_type": link.evidence_type,
                "evidence_quote": link.evidence_quote,
                "explanation": link.explanation,
            }
            for link in causal_links[:80]
        ],
    }
    try:
        result = llm_client.chat_json(SYSTEM_PROMPT, json.dumps(payload, ensure_ascii=False, indent=2))
        mindmap = _mindmap_from_raw(result.get("mindmap"))
    except (LLMError, ValueError, TypeError) as exc:
        LOGGER.warning("LLM mindmap optimization failed: %s. Falling back to rule-based mindmap.", exc)
        return _build_mindmap(title, outline, events)

    LOGGER.info(
        "LLM mindmap optimization finished in %.1fs.",
        time.monotonic() - started_at,
    )
    return mindmap


def _outline_payload(outline: Section) -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    for unit in outline.children:
        if _is_auxiliary_title(unit.title):
            continue
        units.append(
            {
                "title": unit.title,
                "lessons": [
                    {"title": lesson.title}
                    for lesson in unit.children
                    if not _is_auxiliary_title(lesson.title)
                ],
            }
        )
    return units


def _mindmap_from_raw(raw: Any) -> MindmapNode:
    if not isinstance(raw, dict):
        raise ValueError("mindmap must be a JSON object.")
    title = str(raw.get("title") or "教材知识图谱").strip()
    node = MindmapNode(title=title or "教材知识图谱")
    raw_children = raw.get("children", [])
    if isinstance(raw_children, list):
        node.children = [_mindmap_from_raw(child) for child in raw_children if isinstance(child, dict)]
    return node


def _normalize_event_importance(event: HistoricalEvent) -> HistoricalEvent:
    if _has_auxiliary_marker(event.title) or _has_auxiliary_marker(event.basic_description):
        event.importance = "related"
        return event
    event.importance = _normalize_importance(event.importance)
    return event


def _normalize_importance(importance: str) -> str:
    value = importance.strip().lower()
    if value in {"important", "very_major", "major"}:
        return "important"
    if value in {"general", "normal", "ordinary", "minor", "brief"}:
        return "general"
    if value in {"related", "background", "context"}:
        return "related"
    return "general"


def _count_events(events: list[HistoricalEvent], importance: str) -> int:
    return sum(1 for event in events if event.importance == importance)


def _build_mindmap(title: str, outline: Section, events: list[HistoricalEvent]) -> MindmapNode:
    events_by_section: dict[str, list[HistoricalEvent]] = {}
    for event in events:
        events_by_section.setdefault(event.section_title, []).append(event)

    root = MindmapNode(title=title or "教材知识图谱")
    for unit in outline.children:
        if _is_auxiliary_title(unit.title):
            continue
        unit_node = MindmapNode(title=unit.title)
        for lesson in unit.children:
            if _is_auxiliary_title(lesson.title):
                continue
            lesson_node = MindmapNode(title=lesson.title)
            section_titles = [
                child.title
                for child in lesson.children
                if not _is_auxiliary_title(child.title)
            ][:6]
            for section_title in section_titles:
                lesson_node.children.append(MindmapNode(title=section_title))
            section_events = [
                event
                for event in events_by_section.get(lesson.title, [])
                if event.importance in IMPORTANT_EVENT_LEVELS
                and not _has_auxiliary_marker(event.title)
                and not _has_auxiliary_marker(event.basic_description)
            ]
            if section_events:
                event_node = MindmapNode(title="历史事件")
                for event in section_events[:10]:
                    label = f"{event.time_label} {event.title}"
                    event_node.children.append(MindmapNode(title=label))
                lesson_node.children.append(event_node)
            unit_node.children.append(lesson_node)
        root.children.append(unit_node)
    return root


def _is_auxiliary_title(title: str) -> bool:
    compact = "".join(title.split())
    return any(auxiliary in compact for auxiliary in AUXILIARY_SECTION_TITLES)


def _has_auxiliary_marker(text: str) -> bool:
    compact = "".join(text.split())
    return any(auxiliary in compact for auxiliary in AUXILIARY_SECTION_TITLES)


def _event_payload(event: HistoricalEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "title": event.title,
        "time_label": event.time_label,
        "section_title": event.section_title,
        "importance": event.importance,
        "importance_reason": event.importance_reason,
        "basic_description": event.basic_description,
        "people": event.people,
        "places": event.places,
        "keywords": event.keywords,
        "source_refs": [asdict(source_ref) for source_ref in event.source_refs],
    }


def _apply_event_update(event: HistoricalEvent, raw: dict[str, Any]) -> HistoricalEvent:
    event.title = str(raw.get("title") or event.title).strip()
    event.time_label = str(raw.get("time_label") or event.time_label).strip()
    importance = str(raw.get("importance") or event.importance).strip()
    event.importance = _normalize_importance(importance)
    event.importance_reason = str(raw.get("importance_reason") or event.importance_reason).strip()
    event.basic_description = str(raw.get("basic_description") or event.basic_description).strip()
    event.model_expansion = str(raw.get("model_expansion") or event.model_expansion).strip()
    event.people = _string_list(raw.get("people"), event.people)
    event.places = _string_list(raw.get("places"), event.places)
    event.keywords = _string_list(raw.get("keywords"), event.keywords)
    return event


def _string_list(value: Any, default: list[str]) -> list[str]:
    if not isinstance(value, list):
        return default
    return [str(item).strip() for item in value if str(item).strip()]


def _chunks(items: list[HistoricalEvent], size: int) -> list[list[HistoricalEvent]]:
    safe_size = max(1, size)
    return [items[index : index + safe_size] for index in range(0, len(items), safe_size)]


def _stage_clients(
    llm_client: LLMClient | AgentLLMClients | None,
) -> AgentLLMClients | None:
    if llm_client is None:
        return None
    if isinstance(llm_client, AgentLLMClients):
        return llm_client
    return AgentLLMClients(
        extraction=llm_client,
        event_expansion=llm_client,
        importance_calibration=llm_client,
        causality=llm_client,
        mindmap=llm_client,
    )


def _rule_based_events(outline: Section) -> list[HistoricalEvent]:
    events = extract_event_candidates(outline)
    return [_normalize_event_importance(event) for event in events]
