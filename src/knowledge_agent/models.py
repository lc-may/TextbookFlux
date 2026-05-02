"""Data models for textbook knowledge extraction."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class SourceRef:
    """Location of a fact in the parsed textbook output."""

    section_title: str
    page_idx: int | None = None
    quote: str = ""


@dataclass
class DocumentBlock:
    block_type: str
    text: str
    page_idx: int
    level: int | None = None
    bbox: list[int | float] = field(default_factory=list)
    image_path: str | None = None
    captions: list[str] = field(default_factory=list)


@dataclass
class TextbookDocument:
    title: str
    source_dir: str
    blocks: list[DocumentBlock]
    full_markdown: str = ""


@dataclass
class Section:
    title: str
    kind: str
    level: int
    start_page: int | None = None
    end_page: int | None = None
    content: list[str] = field(default_factory=list)
    images: list[str] = field(default_factory=list)
    children: list["Section"] = field(default_factory=list)

    def text(self) -> str:
        parts = [self.title, *self.content]
        for child in self.children:
            parts.append(child.text())
        return "\n".join(part for part in parts if part).strip()


@dataclass
class HistoricalEvent:
    id: str
    title: str
    time_label: str
    sort_key: int | None
    section_title: str
    importance: str
    basic_description: str
    importance_reason: str = ""
    model_expansion: str = ""
    people: list[str] = field(default_factory=list)
    places: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    source_refs: list[SourceRef] = field(default_factory=list)


@dataclass
class CausalLink:
    source_event_id: str
    target_event_id: str
    relation_type: str
    explanation: str
    certainty: str = "certain"
    evidence_type: str = ""
    evidence_quote: str = ""


@dataclass
class MindmapNode:
    title: str
    children: list["MindmapNode"] = field(default_factory=list)


@dataclass
class ReportData:
    title: str
    outline: Section
    events: list[HistoricalEvent]
    causal_links: list[CausalLink]
    mindmap: MindmapNode


def to_plain_data(value: Any) -> Any:
    if hasattr(value, "__dataclass_fields__"):
        return asdict(value)
    if isinstance(value, list):
        return [to_plain_data(item) for item in value]
    if isinstance(value, dict):
        return {key: to_plain_data(item) for key, item in value.items()}
    return value
