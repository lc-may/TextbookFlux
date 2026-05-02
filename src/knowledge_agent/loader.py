"""Load MinerU output files into normalized document blocks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import DocumentBlock, TextbookDocument


IGNORED_BLOCK_TYPES = {"page_header", "page_footer", "header", "footer", "page_number"}


def load_textbook(input_dir: Path) -> TextbookDocument:
    if not input_dir.exists() or not input_dir.is_dir():
        raise FileNotFoundError(f"Input directory not found: {input_dir}")

    blocks = _load_v2_blocks(input_dir)
    if not blocks:
        blocks = _load_flat_blocks(input_dir)
    if not blocks:
        raise FileNotFoundError(f"No MinerU content list found in: {input_dir}")

    full_markdown_path = input_dir / "full.md"
    full_markdown = (
        full_markdown_path.read_text(encoding="utf-8")
        if full_markdown_path.exists()
        else ""
    )

    title = _guess_title(blocks, fallback=input_dir.name)
    return TextbookDocument(
        title=title,
        source_dir=str(input_dir),
        blocks=blocks,
        full_markdown=full_markdown,
    )


def _load_v2_blocks(input_dir: Path) -> list[DocumentBlock]:
    path = input_dir / "content_list_v2.json"
    if not path.exists():
        return []

    raw_pages = json.loads(path.read_text(encoding="utf-8"))
    blocks: list[DocumentBlock] = []
    for page_idx, page_blocks in enumerate(raw_pages):
        for raw in page_blocks:
            block = _parse_v2_block(raw, page_idx)
            if block is not None:
                blocks.append(block)
    return blocks


def _parse_v2_block(raw: dict[str, Any], page_idx: int) -> DocumentBlock | None:
    block_type = raw.get("type", "")
    if block_type in IGNORED_BLOCK_TYPES:
        return None

    content = raw.get("content", {})
    text = ""
    level: int | None = None
    image_path: str | None = None
    captions: list[str] = []

    if block_type == "title":
        text = _join_content_items(content.get("title_content", []))
        level = content.get("level")
    elif block_type == "paragraph":
        text = _join_content_items(content.get("paragraph_content", []))
    elif block_type == "list":
        text = _join_content_items(content.get("list_content", []))
    elif block_type == "image":
        image_source = content.get("image_source", {})
        image_path = image_source.get("path")
        captions = [
            item
            for item in (
                _content_item_text(caption)
                for caption in content.get("image_caption", [])
            )
            if item
        ]
        text = " ".join(captions)
    else:
        text = _join_nested_text(content)

    text = _clean_text(text)
    if not text and not image_path:
        return None

    return DocumentBlock(
        block_type=block_type,
        text=text,
        page_idx=page_idx,
        level=level,
        bbox=raw.get("bbox", []),
        image_path=image_path,
        captions=captions,
    )


def _load_flat_blocks(input_dir: Path) -> list[DocumentBlock]:
    paths = sorted(input_dir.glob("*_content_list.json"))
    if not paths:
        return []

    raw_blocks = json.loads(paths[0].read_text(encoding="utf-8"))
    blocks: list[DocumentBlock] = []
    for raw in raw_blocks:
        block_type = raw.get("type", "")
        if block_type in IGNORED_BLOCK_TYPES:
            continue

        image_path = raw.get("img_path")
        captions = [str(item).strip() for item in raw.get("image_caption", []) if str(item).strip()]
        text = _clean_text(raw.get("text") or " ".join(captions))
        if not text and not image_path:
            continue

        blocks.append(
            DocumentBlock(
                block_type="title" if raw.get("text_level") else block_type,
                text=text,
                page_idx=int(raw.get("page_idx", 0)),
                level=raw.get("text_level"),
                bbox=raw.get("bbox", []),
                image_path=image_path,
                captions=captions,
            )
        )
    return blocks


def _join_content_items(items: list[Any]) -> str:
    return "".join(_content_item_text(item) for item in items)


def _content_item_text(item: Any) -> str:
    if isinstance(item, str):
        return item
    if not isinstance(item, dict):
        return ""
    if item.get("type") == "text":
        return str(item.get("content", ""))
    return _join_nested_text(item)


def _join_nested_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(_join_nested_text(item) for item in value)
    if isinstance(value, dict):
        if "content" in value and isinstance(value["content"], str):
            return value["content"]
        return "".join(_join_nested_text(item) for item in value.values())
    return ""


def _clean_text(text: str) -> str:
    return " ".join(text.replace("\u3000", " ").split())


def _guess_title(blocks: list[DocumentBlock], fallback: str) -> str:
    title_parts: list[str] = []
    for block in blocks[:40]:
        if block.block_type == "title" and block.text:
            title_parts.append(block.text)
        if len(title_parts) >= 4:
            break
    return " ".join(title_parts) or fallback
