"""Command-line interface for the textbook knowledge agent."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .agent import AgentLLMClients, build_report
from .html_renderer import write_html_report
from .llm_client import LLMError
from .llm_config import (
    add_common_llm_args,
    add_session_args,
    build_level_clients,
    config_int,
    level_value,
    positive_int,
)


LOGGER = logging.getLogger(__name__)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract textbook knowledge from a MinerU output directory."
    )
    parser.add_argument(
        "--input-dir",
        required=True,
        help="MinerU output directory, for example out/document_2.",
    )
    parser.add_argument(
        "--output-file",
        default="knowledge_report.html",
        help="Path to the generated HTML report.",
    )
    parser.add_argument(
        "--config-file",
        default=".knowledge_agent",
        help="Configuration file containing basic/advanced OpenAI-compatible session settings.",
    )
    add_session_args(parser)
    add_common_llm_args(parser)
    parser.add_argument("--extraction-level", choices=("basic", "advanced"), default=None)
    parser.add_argument("--event-expansion-level", choices=("basic", "advanced"), default=None)
    parser.add_argument("--importance-calibration-level", choices=("basic", "advanced"), default=None)
    parser.add_argument("--causality-level", choices=("basic", "advanced"), default=None)
    parser.add_argument("--mindmap-level", choices=("basic", "advanced"), default=None)
    parser.add_argument(
        "--max-events-per-chunk",
        type=int,
        default=24,
        help="Maximum event candidates sent to the LLM per request.",
    )
    parser.add_argument(
        "--max-chars-per-chunk",
        type=int,
        default=None,
        help="Maximum source text characters sent in one extraction request.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate the report from rule-based extraction only; no LLM call is made.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"),
        help="Logging level.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    config = _read_config_file(Path(args.config_file))

    llm_client: AgentLLMClients | None = None
    max_chars_per_chunk = 120_000
    if not args.dry_run:
        sessions = build_level_clients(args, config)
        extraction_level = level_value(args.extraction_level, config, ("extraction-level", "extraction_level"), "basic")
        event_expansion_level = level_value(
            args.event_expansion_level,
            config,
            ("event-expansion-level", "event_expansion_level"),
            "basic",
        )
        importance_calibration_level = level_value(
            args.importance_calibration_level,
            config,
            ("importance-calibration-level", "importance_calibration_level"),
            "advanced",
        )
        causality_level = level_value(args.causality_level, config, ("causality-level", "causality_level"), "advanced")
        mindmap_level = level_value(args.mindmap_level, config, ("mindmap-level", "mindmap_level"), "advanced")
        max_chars_per_chunk = positive_int(
            args.max_chars_per_chunk,
            config_int(
                config,
                "max-chars-per-chunk",
                default=120_000,
            ),
            "max-chars-per-chunk",
        )
        LOGGER.info(
            "Using LLM levels: extraction=%s, event_expansion=%s, importance=%s, causality=%s, mindmap=%s.",
            extraction_level,
            event_expansion_level,
            importance_calibration_level,
            causality_level,
            mindmap_level,
        )
        llm_client = AgentLLMClients(
            extraction=sessions.pick(extraction_level),
            event_expansion=sessions.pick(event_expansion_level),
            importance_calibration=sessions.pick(importance_calibration_level),
            causality=sessions.pick(causality_level),
            mindmap=sessions.pick(mindmap_level),
        )

    try:
        report = build_report(
            input_dir=Path(args.input_dir),
            llm_client=llm_client,
            max_events_per_chunk=args.max_events_per_chunk,
            max_chars_per_chunk=max_chars_per_chunk,
        )
        write_html_report(report, Path(args.output_file))
    except (FileNotFoundError, LLMError, RuntimeError, ValueError) as exc:
        LOGGER.error("%s", exc)
        return 1

    LOGGER.info("Knowledge report written to %s", args.output_file)
    return 0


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
