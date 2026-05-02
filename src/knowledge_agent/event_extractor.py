"""Rule-based event candidate extraction for history textbooks."""

from __future__ import annotations

import hashlib
import re

from .models import HistoricalEvent, Section, SourceRef
from .structure import lesson_sections


TIME_RE = re.compile(
    r"(距今约?\d+(?:万)?年|约?公元前\d+年|公元前\d+年|公元\d+年|\d{3,4}年|"
    r"\d+世纪|公元前\d+世纪|夏朝|商朝|西周|东周|春秋|战国|秦朝|西汉|东汉|三国|西晋|东晋|南朝|北朝|北魏)"
)
EVENT_KEYWORDS = (
    "出现",
    "生活",
    "确认",
    "发现",
    "制作",
    "使用",
    "发展",
    "建立",
    "灭亡",
    "统一",
    "分封",
    "改革",
    "变法",
    "起义",
    "战争",
    "战役",
    "迁都",
    "开通",
    "实行",
    "推行",
    "颁布",
    "发明",
    "著成",
    "传入",
    "出土",
    "铸造",
    "修筑",
    "设置",
    "派遣",
    "罢黜",
    "尊崇",
)
MAJOR_KEYWORDS = (
    "统一中国",
    "大一统",
    "商鞅变法",
    "百家争鸣",
    "秦末农民大起义",
    "文景之治",
    "丝绸之路",
    "赤壁之战",
    "孝文帝改革",
    "民族交融",
    "造纸术",
    "《史记》",
    "黄帝",
    "炎帝",
    "禹",
    "夏朝",
    "商朝",
    "西周",
    "秦朝",
    "汉武帝",
)


def extract_event_candidates(outline: Section) -> list[HistoricalEvent]:
    events: list[HistoricalEvent] = []
    seen: set[str] = set()

    for lesson in lesson_sections(outline):
        for sentence in _lesson_sentences(lesson):
            if not _looks_like_event(sentence):
                continue
            time_label = _extract_time_label(sentence)
            title = _event_title(sentence)
            dedupe_key = f"{lesson.title}:{title}:{time_label}"
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            event_id = _event_id(dedupe_key, len(events) + 1)
            importance = _importance(sentence, lesson.title)
            events.append(
                HistoricalEvent(
                    id=event_id,
                    title=title,
                    time_label=time_label or "时间未明确",
                    sort_key=_sort_key(time_label),
                    section_title=lesson.title,
                    importance=importance,
                    basic_description=sentence,
                    people=_extract_people(sentence),
                    places=_extract_places(sentence),
                    keywords=_extract_keywords(sentence),
                    source_refs=[
                        SourceRef(
                            section_title=lesson.title,
                            page_idx=lesson.start_page,
                            quote=sentence[:180],
                        )
                    ],
                )
            )

    return events


def sort_events(events: list[HistoricalEvent]) -> list[HistoricalEvent]:
    return sorted(
        events,
        key=lambda event: (
            event.sort_key is None,
            event.sort_key if event.sort_key is not None else 10**9,
            event.time_label,
            event.title,
        ),
    )


def _lesson_sentences(lesson: Section) -> list[str]:
    text = lesson.text()
    parts = re.split(r"(?<=[。？！；])", text)
    sentences = []
    for part in parts:
        sentence = " ".join(part.split())
        if 12 <= len(sentence) <= 260:
            sentences.append(sentence)
    return sentences


def _looks_like_event(sentence: str) -> bool:
    has_time = TIME_RE.search(sentence) is not None
    has_event_word = any(keyword in sentence for keyword in EVENT_KEYWORDS)
    return has_time and has_event_word


def _extract_time_label(sentence: str) -> str:
    match = TIME_RE.search(sentence)
    return match.group(0) if match else ""


def _event_title(sentence: str) -> str:
    cleaned = re.sub(r"[①②③④⑤⑥⑦⑧⑨]", "", sentence)
    pieces = re.split(r"[，。；：]", cleaned)
    for piece in pieces:
        piece = piece.strip()
        if len(piece) >= 6 and any(keyword in piece for keyword in EVENT_KEYWORDS):
            return _shorten(piece, 34)
    return _shorten(cleaned, 34)


def _importance(sentence: str, lesson_title: str) -> str:
    text = f"{lesson_title} {sentence}"
    if any(keyword in text for keyword in MAJOR_KEYWORDS):
        return "major"
    if any(keyword in text for keyword in ("建立", "灭亡", "统一", "改革", "变法", "起义", "战争")):
        return "normal"
    return "minor"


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


def _extract_people(sentence: str) -> list[str]:
    names = re.findall(r"(炎帝|黄帝|尧|舜|禹|汤|周武王|周平王|秦始皇|陈胜|吴广|刘邦|项羽|汉高祖|汉文帝|汉景帝|汉武帝|张骞|司马迁|蔡伦|华佗|张仲景|曹操|刘备|孙权|司马炎|孝文帝|祖冲之|贾思勰|王羲之|顾恺之)", sentence)
    return sorted(set(names), key=names.index)


def _extract_places(sentence: str) -> list[str]:
    places = re.findall(r"(北京|周口店|黄河|长江|洛阳|镐京|咸阳|长安|西域|丝绸之路|赤壁|江南|平城|建康|成都|南京|辽东|河西走廊)", sentence)
    return sorted(set(places), key=places.index)


def _extract_keywords(sentence: str) -> list[str]:
    return [keyword for keyword in EVENT_KEYWORDS if keyword in sentence][:8]


def _event_id(key: str, index: int) -> str:
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]
    return f"event_{index:03d}_{digest}"


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else f"{text[:limit - 1]}…"
