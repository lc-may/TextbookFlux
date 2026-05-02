"""Command-line interface for the MinerU PDF parser."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .exceptions import MinerUError
from .logging_config import configure_logging
from .models import ParserOptions
from .pipeline import run


LOGGER = logging.getLogger(__name__)


def parse_args(argv: list[str] | None = None) -> ParserOptions:
    parser = argparse.ArgumentParser(
        description="Batch parse PDF files with the MinerU precise parsing API."
    )
    parser.add_argument("--input-dir", default="pdf", help="Directory containing PDF files.")
    parser.add_argument(
        "--pdf-file",
        dest="pdf_files",
        action="append",
        default=[],
        help="PDF file under --input-dir to parse. Can be repeated. Defaults to all PDFs.",
    )
    parser.add_argument("--output-dir", default="out", help="Directory for parsed output.")
    parser.add_argument(
        "--token-file",
        default=".mineru_token",
        help="File that contains the MinerU API token.",
    )
    parser.add_argument(
        "--model-version",
        default="vlm",
        choices=("pipeline", "vlm"),
        help="MinerU model version for PDF parsing.",
    )
    parser.add_argument("--language", default="ch", help="Document language code.")
    parser.add_argument(
        "--extra-format",
        "--export-format",
        dest="extra_formats",
        action="append",
        default=[],
        choices=("docx", "html", "latex"),
        help="Request an extra output format. Can be repeated: docx, html, latex.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=50,
        help="Number of files per MinerU batch request. Max: 50.",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=5.0,
        help="Seconds between batch result polling requests.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=1800.0,
        help="Maximum seconds to wait for one batch.",
    )
    parser.add_argument(
        "--enable-formula",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Enable formula recognition.",
    )
    parser.add_argument(
        "--enable-table",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Enable table recognition.",
    )
    parser.add_argument(
        "--is-ocr",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Enable OCR mode.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"),
        help="Logging level.",
    )
    args = parser.parse_args(argv)

    return ParserOptions(
        input_dir=Path(args.input_dir),
        output_dir=Path(args.output_dir),
        pdf_files=tuple(args.pdf_files),
        token_file=Path(args.token_file),
        model_version=args.model_version,
        language=args.language,
        extra_formats=tuple(dict.fromkeys(args.extra_formats)),
        batch_size=args.batch_size,
        poll_interval=args.poll_interval,
        timeout=args.timeout,
        enable_formula=args.enable_formula,
        enable_table=args.enable_table,
        is_ocr=args.is_ocr,
        log_level=args.log_level,
    )


def main(argv: list[str] | None = None) -> int:
    options = parse_args(argv)
    configure_logging(options.log_level)

    try:
        return run(options)
    except MinerUError as exc:
        LOGGER.error("%s", exc)
        return 1
    except KeyboardInterrupt:
        LOGGER.warning("Interrupted by user.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
