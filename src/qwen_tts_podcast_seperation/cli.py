"""CLI: merge banner-delimited script blocks from Qwen TTS temp WAVs into slide MP3s."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from qwen_tts_podcast.config import DEFAULT_MP3_BITRATE
from qwen_tts_podcast.state import load_state

from .blocks import split_script_blocks
from .slide_merge import SlideSeparationError, build_slide_plans, log_plan_dry_run, run_merge_slides


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Split a completed qwen_tts_podcast *_tts_tmp folder into slide MP3s using "
            "banner (═ line) boundaries in the script."
        ),
    )
    parser.add_argument(
        "--script",
        "--input-file",
        dest="script",
        required=True,
        help="Original podcast script .txt path (same file used when running qwen_tts_podcast).",
    )
    parser.add_argument(
        "--tts-tmp",
        dest="tts_tmp",
        required=True,
        help="Temp directory holding state.json and segment_*.wav (…/.<stem>_tts_tmp).",
    )
    parser.add_argument(
        "--output-dir",
        required=True,
        help="Destination directory for merged slide MP3s.",
    )
    parser.add_argument(
        "--mp3-bitrate",
        type=int,
        default=DEFAULT_MP3_BITRATE,
        help=f"MP3 bitrate in kbps (default {DEFAULT_MP3_BITRATE}).",
    )
    parser.add_argument(
        "--skip-incomplete",
        action="store_true",
        help=(
            "Omit incomplete or missing segment WAVs from a slide instead of aborting "
            "(narration may omit lines compared to full script)."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print block line ranges and merged WAV filenames per slide without writing MP3.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="Increase log verbosity.",
    )
    return parser.parse_args(argv)


def _configure_logging(verbosity: int) -> None:
    level = logging.WARNING
    if verbosity >= 2:
        level = logging.DEBUG
    elif verbosity == 1:
        level = logging.INFO
    logging.basicConfig(level=level, format="%(levelname)s %(name)s %(message)s")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    _configure_logging(args.verbose)

    script_path = Path(args.script).resolve()
    tts_tmp_path = Path(args.tts_tmp).resolve()
    output_dir = Path(args.output_dir).resolve()

    if not script_path.is_file():
        print(f"error: script not found: {script_path}", file=sys.stderr)
        return 2

    state_path = tts_tmp_path / "state.json"
    if not state_path.is_file():
        print(f"error: state.json missing under {tts_tmp_path}", file=sys.stderr)
        return 2

    blocks = split_script_blocks(script_path.read_text(encoding="utf-8"))
    state = load_state(state_path)
    try:
        plans = build_slide_plans(
            blocks,
            tts_tmp_path,
            state,
            skip_incomplete=args.skip_incomplete,
        )
    except SlideSeparationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if not plans:
        print("warning: no slides produced (empty state or no segment lines fall in script blocks?).")
        return 0

    if args.dry_run:
        print(f"Dry-run: {len(plans)} slide(s) -> {output_dir}")
        log_plan_dry_run(plans, output_dir)
        return 0

    try:
        run_merge_slides(plans, output_dir, args.mp3_bitrate)
    except SlideSeparationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"wrote {len(plans)} file(s) to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
