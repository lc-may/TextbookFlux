"""CLI for generating history textbook JSON, podcast text, and PPTX."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .history_content_generator import HistoryContentClients
from .llm_client import LLMError
from .llm_config import add_common_llm_args, add_session_args, build_level_clients, level_value
from .textbook_profile import cli_profile_overrides, load_profile_file, merge_book_profiles
from .textbook_pipeline import DEFAULT_BASENAME, run_history_content_pipeline


LOGGER = logging.getLogger(__name__)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build structured JSON, podcast text, and PPTX from MinerU textbook output."
    )
    parser.add_argument("--input-dir", required=True, help="MinerU output directory.")
    parser.add_argument("--output-dir", default=None, help="Output directory. Defaults to input-dir.")
    parser.add_argument("--basename", default=None, help=f"Output file basename. Defaults to inferred profile or {DEFAULT_BASENAME}.")
    parser.add_argument("--profile-file", default=None, help="Optional JSON BookProfile file used as fallback/override.")
    parser.add_argument("--book-title", default=None, help="Override inferred full book title.")
    parser.add_argument("--topic", default=None, help="Override podcast topic base.")
    parser.add_argument("--audience", default=None, help="Override target audience.")
    parser.add_argument("--duration", default=None, help="Override podcast duration.")
    parser.add_argument("--exam-goal", default=None, help="Override exam/review goal.")
    parser.add_argument(
        "--config-file",
        default=".knowledge_agent",
        help="Config file containing basic/advanced OpenAI-compatible session settings.",
    )
    add_session_args(parser)
    add_common_llm_args(parser)
    parser.add_argument("--profile-level", choices=("basic", "advanced"), default=None)
    parser.add_argument("--knowledge-level", choices=("basic", "advanced"), default=None)
    parser.add_argument("--section-plan-level", choices=("basic", "advanced"), default=None)
    parser.add_argument("--podcast-level", choices=("basic", "advanced"), default=None)
    parser.add_argument("--ppt-level", choices=("basic", "advanced"), default=None)
    parser.add_argument("--dry-run", action="store_true", help="Generate rule-based skeletons without LLM calls.")
    parser.add_argument("--skip-json", action="store_true", help="Reuse existing knowledge JSON if present.")
    parser.add_argument("--skip-podcast", action="store_true", help="Skip podcast TXT generation.")
    parser.add_argument("--skip-pptx", action="store_true", help="Skip PPT outline and PPTX generation.")
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir) if args.output_dir else input_dir
    config = _read_config_file(Path(args.config_file))
    profile_from_file = load_profile_file(Path(args.profile_file)) if args.profile_file else None
    profile_from_cli = cli_profile_overrides(
        book_title=args.book_title,
        topic=args.topic,
        audience=args.audience,
        duration=args.duration,
        exam_goal=args.exam_goal,
        basename=args.basename,
    )
    profile_override = merge_book_profiles(profile_from_file, profile_from_cli) if (profile_from_file or profile_from_cli) else None

    try:
        clients = _build_clients(args, config)
        outputs = run_history_content_pipeline(
            input_dir=input_dir,
            output_dir=output_dir,
            clients=clients,
            dry_run=args.dry_run,
            skip_json=args.skip_json,
            skip_podcast=args.skip_podcast,
            skip_pptx=args.skip_pptx,
            basename=args.basename,
            profile_override=profile_override,
        )
    except (FileNotFoundError, LLMError, RuntimeError, ValueError) as exc:
        LOGGER.error("%s", exc)
        return 1

    LOGGER.info("Done. Knowledge JSON: %s", outputs.knowledge_json)
    if not args.skip_podcast:
        LOGGER.info("Done. Podcast TXT: %s", outputs.podcast_txt)
    if not args.skip_pptx:
        LOGGER.info("Done. PPTX: %s", outputs.pptx)
    return 0


def _build_clients(args: argparse.Namespace, config: dict[str, str]) -> HistoryContentClients:
    if args.dry_run:
        return HistoryContentClients()
    sessions = build_level_clients(args, config)
    profile_level = level_value(args.profile_level, config, ("profile-level", "profile_level"), "basic")
    knowledge_level = level_value(args.knowledge_level, config, ("knowledge-level", "knowledge_level"), "advanced")
    content_plan_level = level_value(
        args.section_plan_level,
        config,
        ("section-plan-level", "section_plan_level", "content-plan-level", "content_plan_level"),
        "advanced",
    )
    podcast_level = level_value(args.podcast_level, config, ("podcast-level", "podcast_level"), "advanced")
    ppt_level = level_value(args.ppt_level, config, ("ppt-level", "ppt_level"), "advanced")
    LOGGER.info(
        "Using LLM levels: profile=%s, knowledge=%s, content_plan=%s, podcast=%s, ppt=%s.",
        profile_level,
        knowledge_level,
        content_plan_level,
        podcast_level,
        ppt_level,
    )
    return HistoryContentClients(
        profile=sessions.pick(profile_level),
        knowledge=sessions.pick(knowledge_level),
        content_plan=sessions.pick(content_plan_level),
        podcast=sessions.pick(podcast_level),
        ppt=sessions.pick(ppt_level),
    )


def _read_config_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    config: dict[str, str] = {}
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            key, value = line.split("=", 1)
        elif ":" in line:
            key, value = line.split(":", 1)
        else:
            raise ValueError(f"Invalid config line {line_number} in {path}: {raw_line}")
        key = key.strip()
        value = value.strip().strip("\"'")
        if key:
            config[key] = value
    return config


if __name__ == "__main__":
    sys.exit(main())
