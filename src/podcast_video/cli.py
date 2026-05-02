"""CLI: combine PPTX slide PNGs with per-slide MP3 narration into one MP4."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .exceptions import BinaryNotFoundError, ExportError, FFmpegError, PodcastVideoError, SlideMismatchError
from .pipeline import build_podcast_mp4


LOGGER = logging.getLogger(__name__)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Export PPTX slides to PNG (LibreOffice PPTX→PDF, then pdftoppm per page), "
            "normalize to 1080p (ffmpeg), mux with slide_NNN.mp3 narration, prepend silence "
            "on slides 2+ (default 0.5 s), concatenate into one H.264 + AAC MP4."
        ),
    )
    parser.add_argument(
        "--pptx",
        type=Path,
        default=None,
        help="Source .pptx path (required unless --skip-export).",
    )
    parser.add_argument(
        "--images-dir",
        type=Path,
        required=True,
        help="Directory for slide_NNN.png output (written by export step).",
    )
    parser.add_argument(
        "--audios-dir",
        type=Path,
        required=True,
        help="Directory containing slide_NNN.mp3 narration files.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("video/podcast_video.mp4"),
        help="Destination MP4 path (default: video/podcast_video.mp4).",
    )
    parser.add_argument(
        "--skip-export",
        action="store_true",
        help="Skip LibreOffice export; reuse existing slide_*.png under --images-dir.",
    )
    parser.add_argument(
        "--audio-delay",
        type=float,
        default=0.5,
        help="Seconds of silence before audio on slide 002 and later (default: 0.5).",
    )
    parser.add_argument(
        "--soffice-timeout",
        type=int,
        default=600,
        help="Seconds to wait for LibreOffice PDF export and pdftoppm (default: 600).",
    )
    parser.add_argument(
        "--pdf-dpi",
        type=int,
        default=200,
        help="Rasterization DPI for pdftoppm before scaling to 1080p (default: 200).",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Verbose logging.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.skip_export and args.pptx is None:
        print("error: --pptx is required unless --skip-export is set.", file=sys.stderr)
        return 2
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)

    try:
        out = build_podcast_mp4(
            pptx_path=args.pptx,
            images_dir=args.images_dir,
            audios_dir=args.audios_dir,
            output_mp4=args.output,
            skip_export=args.skip_export,
            audio_delay_seconds=args.audio_delay,
            soffice_timeout_sec=args.soffice_timeout,
            pdf_render_dpi=args.pdf_dpi,
        )
        print(f"wrote {out}")
        return 0
    except BinaryNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (ExportError, SlideMismatchError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except FFmpegError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except PodcastVideoError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
