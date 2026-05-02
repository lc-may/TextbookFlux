from __future__ import annotations

import logging
import shutil
from pathlib import Path

from .exceptions import BinaryNotFoundError, ExportError
from .ffmpeg_slides import (
    concat_segments,
    encode_slide_segment,
    find_ffmpeg,
    list_slide_assets,
    max_slide_audio_index,
    max_slide_png_index,
    normalize_slide_pngs,
    prune_slide_pngs_above,
    sorted_slide_png_paths,
)
from .soffice_export import export_pptx_to_pngs, find_pdftoppm, find_soffice

LOGGER = logging.getLogger(__name__)
def build_podcast_mp4(
    *,
    pptx_path: Path | None,
    images_dir: Path,
    audios_dir: Path,
    output_mp4: Path,
    skip_export: bool = False,
    audio_delay_seconds: float = 0.5,
    soffice_timeout_sec: int = 600,
    pdf_render_dpi: int = 200,
) -> Path:
    """
    Full pipeline: PPTX → slide_NNN.png (unless skip_export) → normalize 1080p →
    per-slide clips (audio delay from slide 2) → concat to one MP4.
    """
    images_dir = images_dir.resolve()
    audios_dir = audios_dir.resolve()
    output_mp4 = output_mp4.resolve()

    try:
        find_ffmpeg()
    except BinaryNotFoundError:
        raise
    from .ffmpeg_slides import find_ffprobe

    find_ffprobe()
    if not skip_export:
        if pptx_path is None:
            raise ExportError("--pptx is required unless --skip-export is set.")
        find_soffice()
        find_pdftoppm()
        paths = export_pptx_to_pngs(
            Path(pptx_path),
            images_dir,
            timeout_sec=soffice_timeout_sec,
            pdf_render_dpi=pdf_render_dpi,
        )
        normalize_slide_pngs(paths)
    else:
        paths = sorted_slide_png_paths(images_dir)
        if not paths:
            raise ExportError(f"No slide_*.png found under {images_dir} (--skip-export).")
        normalize_slide_pngs(paths)

    max_aud = max_slide_audio_index(audios_dir)
    max_img = max_slide_png_index(images_dir)
    if max_img is not None and max_img > max_aud:
        removed = prune_slide_pngs_above(images_dir, max_aud)
        LOGGER.warning(
            "Dropped %s slide PNG(s) above last slide_%03d.mp3 (PDF/export often adds a stray page): %s",
            len(removed),
            max_aud,
            removed,
        )

    indices, img_map, aud_map = list_slide_assets(images_dir, audios_dir)
    delay_ms = int(round(max(0.0, audio_delay_seconds) * 1000))

    seg_paths: list[Path] = []
    tmp_root = output_mp4.parent / ".tmp_podcast_segments"
    tmp_root.mkdir(parents=True, exist_ok=True)
    try:
        for idx in indices:
            seg = tmp_root / f"seg_{idx:03d}.mp4"
            encode_slide_segment(
                img_map[idx],
                aud_map[idx],
                seg,
                slide_index=idx,
                audio_lead_delay_ms=delay_ms,
            )
            seg_paths.append(seg)

        concat_segments(seg_paths, output_mp4)
    finally:
        if tmp_root.exists():
            shutil.rmtree(tmp_root, ignore_errors=True)

    return output_mp4
