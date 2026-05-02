"""Render PPTX files from model-generated slide specs."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any


LOGGER = logging.getLogger(__name__)


def write_pptx(outline: dict[str, Any], *, output_path: Path, image_root: Path) -> None:
    """Render a PPTX deck from a ``{"slides": [...]}`` outline."""
    try:
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN
        from pptx.util import Inches, Pt
    except ImportError as exc:
        raise RuntimeError(
            "python-pptx is required to generate PPTX files. Install it with `pip install python-pptx`."
        ) from exc

    slides = outline.get("slides")
    if not isinstance(slides, list) or not slides:
        raise ValueError("PPT outline must contain a non-empty 'slides' list.")

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    for index, raw_slide in enumerate(slides, start=1):
        if not isinstance(raw_slide, dict):
            continue
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        _add_background(slide, prs, RGBColor(248, 246, 239))

        title = str(raw_slide.get("title") or f"第 {index} 页")
        section = str(raw_slide.get("section") or "")
        bullets = [str(item).strip() for item in raw_slide.get("bullets", []) if str(item).strip()]
        exam_angle = str(raw_slide.get("exam_angle") or "").strip()
        images = [item for item in raw_slide.get("images", []) if isinstance(item, dict)]

        _add_header(slide, title, section, index, Inches, Pt, RGBColor)
        _add_bullets(slide, bullets, exam_angle, images, Inches, Pt, RGBColor)
        _add_images(slide, images, image_root, Inches, Pt, RGBColor, PP_ALIGN)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(output_path)


def _add_background(slide: Any, prs: Any, color: Any) -> None:
    shape = slide.shapes.add_shape(1, 0, 0, prs.slide_width, prs.slide_height)
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    shape.line.fill.background()
    slide.shapes._spTree.remove(shape._element)
    slide.shapes._spTree.insert(2, shape._element)


def _add_header(slide: Any, title: str, section: str, index: int, Inches: Any, Pt: Any, RGBColor: Any) -> None:
    if section:
        box = slide.shapes.add_textbox(Inches(0.65), Inches(0.28), Inches(9.6), Inches(0.35))
        paragraph = box.text_frame.paragraphs[0]
        paragraph.text = section
        paragraph.font.size = Pt(12)
        paragraph.font.bold = True
        paragraph.font.color.rgb = RGBColor(122, 79, 41)
        paragraph.font.name = "Microsoft YaHei"

    title_box = slide.shapes.add_textbox(Inches(0.65), Inches(0.72), Inches(10.8), Inches(0.8))
    paragraph = title_box.text_frame.paragraphs[0]
    paragraph.text = title
    paragraph.font.size = Pt(28 if len(title) <= 24 else 24)
    paragraph.font.bold = True
    paragraph.font.color.rgb = RGBColor(54, 44, 35)
    paragraph.font.name = "Microsoft YaHei"

    page_box = slide.shapes.add_textbox(Inches(12.15), Inches(0.35), Inches(0.7), Inches(0.35))
    page_paragraph = page_box.text_frame.paragraphs[0]
    page_paragraph.text = str(index)
    page_paragraph.font.size = Pt(10)
    page_paragraph.font.color.rgb = RGBColor(138, 119, 94)


def _add_bullets(
    slide: Any,
    bullets: list[str],
    exam_angle: str,
    images: list[dict[str, Any]],
    Inches: Any,
    Pt: Any,
    RGBColor: Any,
) -> None:
    width = Inches(7.1 if images else 11.6)
    box = slide.shapes.add_textbox(Inches(0.8), Inches(1.75), width, Inches(3.9))
    frame = box.text_frame
    frame.word_wrap = True
    frame.clear()
    if not bullets:
        bullets = ["正式运行时由模型补充本页要点。"]
    for bullet_index, bullet in enumerate(bullets[:5]):
        paragraph = frame.paragraphs[0] if bullet_index == 0 else frame.add_paragraph()
        paragraph.text = bullet
        paragraph.level = 0
        paragraph.font.size = Pt(19)
        paragraph.font.color.rgb = RGBColor(58, 58, 58)
        paragraph.font.name = "Microsoft YaHei"
        paragraph.space_after = Pt(8)

    if exam_angle:
        angle_box = slide.shapes.add_textbox(Inches(0.8), Inches(5.78), width, Inches(0.75))
        angle_frame = angle_box.text_frame
        angle_frame.word_wrap = True
        paragraph = angle_frame.paragraphs[0]
        paragraph.text = f"常考角度：{exam_angle}"
        paragraph.font.size = Pt(15)
        paragraph.font.bold = True
        paragraph.font.color.rgb = RGBColor(122, 79, 41)
        paragraph.font.name = "Microsoft YaHei"


def _add_images(
    slide: Any,
    images: list[dict[str, Any]],
    image_root: Path,
    Inches: Any,
    Pt: Any,
    RGBColor: Any,
    PP_ALIGN: Any,
) -> None:
    if not images:
        return

    left = Inches(8.55)
    top = Inches(1.78)
    max_width = Inches(3.9)
    max_height = Inches(3.2)
    image = images[0]
    raw_path = str(image.get("path") or "").strip()
    resolved = image_root / raw_path if raw_path else None
    if resolved is not None and resolved.exists():
        try:
            slide.shapes.add_picture(str(resolved), left, top, width=max_width, height=max_height)
        except Exception as exc:  # pragma: no cover - depends on image decoder support.
            LOGGER.warning("Failed to add image %s: %s", resolved, exc)
            _add_missing_image_box(slide, raw_path, left, top, max_width, max_height, Inches, Pt, RGBColor)
    else:
        _add_missing_image_box(slide, raw_path, left, top, max_width, max_height, Inches, Pt, RGBColor)

    caption = str(image.get("caption") or raw_path or "").strip()
    if caption:
        caption_box = slide.shapes.add_textbox(left, Inches(5.1), max_width, Inches(0.65))
        frame = caption_box.text_frame
        frame.word_wrap = True
        paragraph = frame.paragraphs[0]
        paragraph.text = caption
        paragraph.alignment = PP_ALIGN.CENTER
        paragraph.font.size = Pt(11)
        paragraph.font.color.rgb = RGBColor(93, 80, 64)
        paragraph.font.name = "Microsoft YaHei"


def _add_missing_image_box(
    slide: Any,
    raw_path: str,
    left: Any,
    top: Any,
    width: Any,
    height: Any,
    Inches: Any,
    Pt: Any,
    RGBColor: Any,
) -> None:
    shape = slide.shapes.add_shape(1, left, top, width, height)
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor(236, 231, 220)
    shape.line.color.rgb = RGBColor(190, 175, 150)
    text_frame = shape.text_frame
    text_frame.word_wrap = True
    paragraph = text_frame.paragraphs[0]
    paragraph.text = f"图片占位\n{raw_path}" if raw_path else "图片占位"
    paragraph.font.size = Pt(12)
    paragraph.font.color.rgb = RGBColor(115, 102, 84)
    paragraph.font.name = "Microsoft YaHei"
