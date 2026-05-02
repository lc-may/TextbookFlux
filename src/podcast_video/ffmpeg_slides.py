from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .exceptions import BinaryNotFoundError, FFmpegError, SlideMismatchError

_SLIDE_RE = re.compile(r"^slide_(\d+)\.(?:png|mp3)$", re.IGNORECASE)

TARGET_W, TARGET_H = 1920, 1080


def find_ffmpeg() -> str:
    p = shutil.which("ffmpeg")
    if not p:
        raise BinaryNotFoundError("'ffmpeg' not found in PATH.")
    return p


def find_ffprobe() -> str:
    p = shutil.which("ffprobe")
    if not p:
        raise BinaryNotFoundError("'ffprobe' not found in PATH.")
    return p


def _run(cmd: list[str], *, what: str) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise FFmpegError(f"{what} failed (exit {proc.returncode}): {err}")


def normalize_png_1080p(
    png_path: Path,
    *,
    ffmpeg_bin: str | None = None,
    overwrite: bool = True,
) -> None:
    """Scale/pad PNG in place to 1920×1080 (RGB) for consistent H.264 input."""
    ffmpeg = ffmpeg_bin or find_ffmpeg()
    png_path = png_path.resolve()
    vf = (
        f"scale={TARGET_W}:{TARGET_H}:force_original_aspect_ratio=decrease,"
        f"pad={TARGET_W}:{TARGET_H}:(ow-iw)/2:(oh-ih)/2,format=rgb24"
    )
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        out_tmp = Path(tmp.name)
    try:
        cmd = [
            ffmpeg,
            "-nostdin",
            "-y" if overwrite else "-n",
            "-i",
            str(png_path),
            "-vf",
            vf,
            str(out_tmp),
        ]
        _run(cmd, what="ffmpeg normalize PNG")
        out_tmp.replace(png_path)
    finally:
        out_tmp.unlink(missing_ok=True)


def normalize_slide_pngs(paths: list[Path], *, ffmpeg_bin: str | None = None) -> None:
    for p in paths:
        normalize_png_1080p(p, ffmpeg_bin=ffmpeg_bin)


def probe_audio_channels(mp3_path: Path, *, ffprobe_bin: str | None = None) -> int:
    ffprobe = ffprobe_bin or find_ffprobe()
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-select_streams",
        "a:0",
        "-show_entries",
        "stream=channels",
        "-of",
        "json",
        str(mp3_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise FFmpegError(f"ffprobe failed: {(proc.stderr or '').strip()}")
    try:
        data = json.loads(proc.stdout)
        streams = data.get("streams") or []
        if not streams:
            raise KeyError("no streams")
        ch = int(streams[0]["channels"])
    except (json.JSONDecodeError, KeyError, ValueError, IndexError) as exc:
        raise FFmpegError(f"Could not parse channel count for {mp3_path}") from exc
    return max(1, ch)


def adelay_ms_for_channels(delay_ms: int, channels: int) -> str:
    """Return adelay filter argument: one delay per channel, pipe-separated."""
    parts = [str(delay_ms)] * channels
    return "|".join(parts)


def max_slide_audio_index(audios_dir: Path) -> int:
    """Largest numeric index among slide_NNN.mp3 filenames."""
    indexes: list[int] = []
    audios_dir = audios_dir.resolve()
    for p in audios_dir.glob("slide_*.mp3"):
        m = _SLIDE_RE.match(p.name)
        if m:
            indexes.append(int(m.group(1)))
    if not indexes:
        raise FFmpegError(f"No slide_*.mp3 under {audios_dir}")
    return max(indexes)


def sorted_slide_png_paths(images_dir: Path) -> list[Path]:
    """All slide_NNN.png under ``images_dir`` ordered by ascending slide index."""
    images_dir = images_dir.resolve()
    items: list[tuple[int, Path]] = []
    for p in images_dir.glob("slide_*.png"):
        m = _SLIDE_RE.match(p.name)
        if m:
            items.append((int(m.group(1)), p.resolve()))
    return [p for _, p in sorted(items, key=lambda t: t[0])]


def max_slide_png_index(images_dir: Path) -> int | None:
    """Largest numeric index among slide_NNN.png (None if missing)."""
    indexes: list[int] = []
    images_dir = images_dir.resolve()
    for p in images_dir.glob("slide_*.png"):
        m = _SLIDE_RE.match(p.name)
        if m:
            indexes.append(int(m.group(1)))
    return max(indexes) if indexes else None


def prune_slide_pngs_above(images_dir: Path, max_slide: int) -> list[int]:
    """Remove slide_NNN.png for N > max_slide (PDF export may add a trailing blank page)."""
    removed: list[int] = []
    images_dir = images_dir.resolve()
    for p in list(images_dir.glob("slide_*.png")):
        m = _SLIDE_RE.match(p.name)
        if not m:
            continue
        idx = int(m.group(1))
        if idx > max_slide:
            p.unlink(missing_ok=True)
            removed.append(idx)
    return sorted(removed)


def list_slide_assets(images_dir: Path, audios_dir: Path) -> tuple[list[int], dict[int, Path], dict[int, Path]]:
    """
    Discover slide indices from slide_NNN.png and slide_NNN.mp3 filenames.
    Returns sorted indices and maps index -> paths.
    """
    img_map: dict[int, Path] = {}
    for p in images_dir.glob("slide_*.png"):
        m = _SLIDE_RE.match(p.name)
        if m:
            img_map[int(m.group(1))] = p.resolve()

    audio_map: dict[int, Path] = {}
    for p in audios_dir.glob("slide_*.mp3"):
        m = _SLIDE_RE.match(p.name)
        if m:
            audio_map[int(m.group(1))] = p.resolve()

    if not img_map:
        raise FFmpegError(f"No slide_*.png under {images_dir}")
    if not audio_map:
        raise FFmpegError(f"No slide_*.mp3 under {audios_dir}")

    img_keys = set(img_map.keys())
    aud_keys = set(audio_map.keys())
    if img_keys != aud_keys:
        missing_img = sorted(aud_keys - img_keys)
        missing_aud = sorted(img_keys - aud_keys)
        parts = []
        if missing_img:
            parts.append(f"missing PNG for slides {missing_img}")
        if missing_aud:
            parts.append(f"missing MP3 for slides {missing_aud}")
        raise SlideMismatchError("; ".join(parts))

    indices = sorted(img_keys)
    return indices, img_map, audio_map


def encode_slide_segment(
    png_path: Path,
    mp3_path: Path,
    out_mp4: Path,
    *,
    slide_index: int,
    audio_lead_delay_ms: int,
    ffmpeg_bin: str | None = None,
    ffprobe_bin: str | None = None,
) -> None:
    """
    Encode one still-image + narration clip. slide_index>=2 gets audio delayed by audio_lead_delay_ms.
    """
    ffmpeg = ffmpeg_bin or find_ffmpeg()
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    if slide_index <= 1 or audio_lead_delay_ms <= 0:
        cmd = [
            ffmpeg,
            "-nostdin",
            "-y",
            "-loop",
            "1",
            "-framerate",
            "25",
            "-i",
            str(png_path),
            "-i",
            str(mp3_path),
            "-vf",
            "format=yuv420p",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-tune",
            "stillimage",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            str(out_mp4),
        ]
        _run(cmd, what=f"ffmpeg segment slide_{slide_index:03d}")
        return

    ch = probe_audio_channels(mp3_path, ffprobe_bin=ffprobe_bin)
    delay_arg = adelay_ms_for_channels(audio_lead_delay_ms, ch)

    cmd = [
        ffmpeg,
        "-nostdin",
        "-y",
        "-loop",
        "1",
        "-framerate",
        "25",
        "-i",
        str(png_path),
        "-i",
        str(mp3_path),
        "-filter_complex",
        f"[1:a]adelay={delay_arg}[aout]",
        "-map",
        "0:v",
        "-map",
        "[aout]",
        "-vf",
        "format=yuv420p",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-tune",
        "stillimage",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        str(out_mp4),
    ]
    _run(cmd, what=f"ffmpeg segment slide_{slide_index:03d}")


def concat_segments(segment_paths: list[Path], output_mp4: Path, *, ffmpeg_bin: str | None = None) -> None:
    """Concatenate segment MP4s with a single re-encode to H.264 + AAC."""
    ffmpeg = ffmpeg_bin or find_ffmpeg()
    output_mp4 = output_mp4.resolve()
    output_mp4.parent.mkdir(parents=True, exist_ok=True)

    list_path = output_mp4.parent / ".concat_list.txt"
    lines = []
    for p in segment_paths:
        # concat demuxer requires escaped paths for special chars
        quoted = str(p.resolve()).replace("'", "'\\''")
        lines.append(f"file '{quoted}'")
    list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        cmd = [
            ffmpeg,
            "-nostdin",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_path),
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(output_mp4),
        ]
        _run(cmd, what="ffmpeg concat")
    finally:
        list_path.unlink(missing_ok=True)
