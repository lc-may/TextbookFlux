"""End-to-end pipeline for history textbook content generation."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from .history_content_generator import (
    HistoryContentClients,
    generate_content_plan,
    generate_knowledge_json,
    generate_podcast_text,
    generate_ppt_outline,
    infer_book_profile,
    index_to_json_data,
    write_json,
)
from .podcast_writer import extract_podcast_sections, validate_podcast_script, write_podcast_script
from .pptx_writer import write_pptx
from .textbook_parser import parse_textbook_index
from .textbook_profile import content_plan_to_data, default_book_profile, merge_book_profiles
from .textbook_schema import BookProfile, PipelineOutputs, to_plain_data


LOGGER = logging.getLogger(__name__)
DEFAULT_BASENAME = "历史教材"


def run_history_content_pipeline(
    *,
    input_dir: Path,
    output_dir: Path,
    clients: HistoryContentClients,
    dry_run: bool = False,
    skip_json: bool = False,
    skip_podcast: bool = False,
    skip_pptx: bool = False,
    basename: str | None = None,
    profile_override: BookProfile | None = None,
) -> PipelineOutputs:
    output_dir.mkdir(parents=True, exist_ok=True)

    LOGGER.info("Parsing textbook from %s.", input_dir)
    profile_hint = merge_book_profiles(default_book_profile(), profile_override)
    preliminary_index = parse_textbook_index(input_dir, profile=profile_hint)
    inferred_profile = infer_book_profile(
        preliminary_index,
        client=clients.profile,
        dry_run=dry_run,
        fallback_name=input_dir.name,
    )
    profile = merge_book_profiles(default_book_profile(), inferred_profile, profile_override)
    output_basename = basename or profile.basename or DEFAULT_BASENAME

    profile_path = output_dir / f"{output_basename}_book_profile.json"
    content_plan_path = output_dir / f"{output_basename}_content_plan.json"
    knowledge_path = output_dir / f"{output_basename}_重大事件考点.json"
    podcast_path = output_dir / f"{output_basename}_考点强化播客讲解稿.txt"
    ppt_outline_path = output_dir / f"{output_basename}_PPT大纲.json"
    pptx_path = output_dir / f"{output_basename}_考点强化PPT.pptx"
    index_path = output_dir / f"{output_basename}_教材结构索引.json"

    index = parse_textbook_index(input_dir, profile=profile)
    write_json(to_plain_data(profile), profile_path)
    write_json(index_to_json_data(index), index_path)
    LOGGER.info("Book profile written to %s.", profile_path)
    LOGGER.info("Textbook index written to %s.", index_path)

    if skip_json and knowledge_path.exists():
        knowledge_json = _read_json(knowledge_path)
        LOGGER.info("Reusing existing knowledge JSON: %s.", knowledge_path)
    else:
        knowledge_json = generate_knowledge_json(
            index,
            client=clients.knowledge,
            profile=profile,
            dry_run=dry_run,
        )
        write_json(knowledge_json, knowledge_path)
        LOGGER.info("Knowledge JSON written to %s.", knowledge_path)

    content_plan = generate_content_plan(
        knowledge_json,
        profile=profile,
        client=clients.content_plan,
        dry_run=dry_run,
    )
    write_json(content_plan_to_data(content_plan), content_plan_path)
    LOGGER.info("Content plan written to %s.", content_plan_path)

    podcast_text: str | None = None
    if not skip_podcast:
        podcast_text = generate_podcast_text(
            knowledge_json,
            client=clients.podcast,
            dry_run=dry_run,
            content_plan=content_plan,
        )
        write_podcast_script(podcast_text, podcast_path)
        errors = validate_podcast_script(podcast_text)
        if errors:
            raise ValueError("Podcast script validation failed: " + "; ".join(errors))
        LOGGER.info("Podcast script written to %s.", podcast_path)
    elif podcast_path.exists():
        podcast_text = podcast_path.read_text(encoding="utf-8")
        errors = validate_podcast_script(podcast_text)
        if errors:
            raise ValueError("Existing podcast script validation failed: " + "; ".join(errors))
        LOGGER.info("Using existing podcast script for PPT section alignment: %s.", podcast_path)

    if not skip_pptx:
        podcast_sections = extract_podcast_sections(podcast_text) if podcast_text else []
        if podcast_sections:
            LOGGER.info("Constraining PPT sections from podcast: %s.", " | ".join(podcast_sections))
        else:
            LOGGER.warning("No podcast sections available; PPT will only use JSON-level alignment.")
        ppt_outline = generate_ppt_outline(
            knowledge_json,
            client=clients.ppt,
            dry_run=dry_run,
            podcast_sections=podcast_sections,
        )
        write_json(ppt_outline, ppt_outline_path)
        write_pptx(ppt_outline, output_path=pptx_path, image_root=input_dir)
        LOGGER.info("PPT outline written to %s.", ppt_outline_path)
        LOGGER.info("PPTX written to %s.", pptx_path)

    return PipelineOutputs(
        knowledge_json=str(knowledge_path),
        podcast_txt=str(podcast_path),
        pptx=str(pptx_path),
        ppt_outline_json=str(ppt_outline_path),
        book_profile_json=str(profile_path),
        content_plan_json=str(content_plan_path),
    )


def _read_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return data
