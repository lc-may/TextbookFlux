"""Schemas for the history textbook content generation pipeline."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class BookProfile:
    book_title: str = ""
    short_title: str = ""
    subject: str = "历史"
    grade: str = ""
    volume: str = ""
    audience: str = "期末/中考复习的初中学生"
    duration: str = "30-40 分钟"
    exam_goal: str = "期末/中考考点强化"
    basename: str = ""
    image_dir: str = "images"
    toc_titles: list[str] = field(default_factory=lambda: ["目录"])
    toc_end_markers: list[str] = field(default_factory=lambda: ["附录", "大事年表"])
    sidebar_titles: list[str] = field(
        default_factory=lambda: ["相关史事", "问题思考", "材料研读", "知识拓展", "课后活动"]
    )
    related_history_titles: list[str] = field(default_factory=lambda: ["相关史事"])
    question_titles: list[str] = field(default_factory=lambda: ["问题思考"])
    unit_patterns: list[str] = field(default_factory=lambda: [r"^第[一二三四五六七八九十百千]+单元"])
    lesson_patterns: list[str] = field(
        default_factory=lambda: [r"^第\s*(\d+)\s*课\s*(.*)$", r"^第\s*([一二三四五六七八九十百千]+)\s*课\s*(.*)$"]
    )
    enable_sidebar_bbox_resume: bool = True
    sidebar_resume_left_threshold: float = 250.0


@dataclass
class ContentPlanSection:
    title: str
    source_units: list[str] = field(default_factory=list)
    source_lessons: list[str] = field(default_factory=list)
    why_grouped: str = ""
    importance_focus: str = ""
    suggested_slide_count: int = 2


@dataclass
class ContentPlan:
    topic: str
    audience: str
    duration: str
    sections: list[ContentPlanSection] = field(default_factory=list)


@dataclass
class ImageRef:
    path: str
    caption: str = ""
    page_idx: int | None = None
    bbox: list[int | float] = field(default_factory=list)
    exists: bool = False
    why_relevant: str = ""


@dataclass
class Sidebar:
    title: str
    text: str = ""
    page_idx: int | None = None
    images: list[ImageRef] = field(default_factory=list)


@dataclass
class TextbookSection:
    title: str
    text: str = ""
    page_idx: int | None = None
    sidebars: list[Sidebar] = field(default_factory=list)
    images: list[ImageRef] = field(default_factory=list)


@dataclass
class Lesson:
    number: int | None
    title: str
    intro_text: str = ""
    start_page: int | None = None
    end_page: int | None = None
    sections: list[TextbookSection] = field(default_factory=list)
    sidebars: list[Sidebar] = field(default_factory=list)
    images: list[ImageRef] = field(default_factory=list)


@dataclass
class Unit:
    title: str
    subtitle: str = ""
    start_page: int | None = None
    end_page: int | None = None
    lessons: list[Lesson] = field(default_factory=list)


@dataclass
class TextbookIndex:
    title: str
    source_dir: str
    images_dir: str
    units: list[Unit] = field(default_factory=list)
    images: list[ImageRef] = field(default_factory=list)


@dataclass
class PipelineOutputs:
    knowledge_json: str
    podcast_txt: str
    pptx: str
    ppt_outline_json: str
    book_profile_json: str = ""
    content_plan_json: str = ""


def to_plain_data(value: Any) -> Any:
    if hasattr(value, "__dataclass_fields__"):
        return asdict(value)
    if isinstance(value, list):
        return [to_plain_data(item) for item in value]
    if isinstance(value, dict):
        return {key: to_plain_data(item) for key, item in value.items()}
    return value
