from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .exceptions import BinaryNotFoundError, ExportError


def find_soffice() -> str:
    """Return path to LibreOffice soffice (or libreoffice) binary."""
    for name in ("soffice", "libreoffice"):
        path = shutil.which(name)
        if path:
            return path
    raise BinaryNotFoundError(
        "Neither 'soffice' nor 'libreoffice' found in PATH. Install LibreOffice."
    )


def find_pdftoppm() -> str:
    """Return path to pdftoppm (Poppler). Required to split multi-slide PDF into PNGs."""
    path = shutil.which("pdftoppm")
    if not path:
        raise BinaryNotFoundError(
            "'pdftoppm' not found in PATH. Install poppler-utils (e.g. apt install poppler-utils) "
            "so every PPTX slide can be exported (LibreOffice direct PNG export often yields only one slide)."
        )
    return path


_PDPTOPPM_PAGE = re.compile(r"-(\d+)\.png$", re.IGNORECASE)


def _pdftoppm_sort_key(path: Path) -> tuple[int, str]:
    m = _PDPTOPPM_PAGE.search(path.name)
    if m:
        return (int(m.group(1)), path.name.lower())
    return (0, path.name.lower())


def _pick_pdf(tmp_path: Path, pptx_path: Path) -> Path:
    pdfs = sorted(tmp_path.glob("*.pdf"))
    if not pdfs:
        raise ExportError(f"No PDF produced from {pptx_path} (check LibreOffice logs).")
    expected = pptx_path.with_suffix(".pdf").name
    for p in pdfs:
        if p.name == expected:
            return p
    return max(pdfs, key=lambda p: p.stat().st_mtime)


def export_pptx_to_pngs(
    pptx_path: Path,
    images_dir: Path,
    *,
    soffice_bin: str | None = None,
    pdftoppm_bin: str | None = None,
    pdf_render_dpi: int = 200,
    timeout_sec: int = 600,
) -> list[Path]:
    """
    Export each PPTX slide to PNG via LibreOffice (PPTX→PDF→PNG).

    LibreOffice ``--convert-to png`` often exports only the first Impress slide; converting
    to PDF first reliably produces every page. Pages are rasterized with ``pdftoppm`` then
    renamed ``slide_001.png``, ...
    """
    pptx_path = pptx_path.resolve()
    if not pptx_path.is_file():
        raise ExportError(f"PPTX not found: {pptx_path}")

    images_dir = images_dir.resolve()
    images_dir.mkdir(parents=True, exist_ok=True)

    soffice = soffice_bin or find_soffice()
    pdftoppm = pdftoppm_bin or find_pdftoppm()

    with tempfile.TemporaryDirectory(prefix="pptx_png_") as tmp:
        tmp_path = Path(tmp)

        pdf_cmd = [
            soffice,
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(tmp_path),
            str(pptx_path),
        ]
        try:
            pdf_proc = subprocess.run(
                pdf_cmd,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ExportError(f"LibreOffice PDF export timed out after {timeout_sec}s") from exc

        if pdf_proc.returncode != 0:
            err = (pdf_proc.stderr or pdf_proc.stdout or "").strip()
            raise ExportError(
                f"LibreOffice PDF export failed (exit {pdf_proc.returncode}): {err or 'no output'}"
            )

        pdf_path = _pick_pdf(tmp_path, pptx_path)
        prefix = tmp_path / "slide"
        ppm_cmd = [
            pdftoppm,
            "-png",
            "-r",
            str(pdf_render_dpi),
            str(pdf_path),
            str(prefix),
        ]
        try:
            ppm_proc = subprocess.run(
                ppm_cmd,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                check=False,
                cwd=str(tmp_path),
            )
        except subprocess.TimeoutExpired as exc:
            raise ExportError(f"pdftoppm timed out after {timeout_sec}s") from exc

        if ppm_proc.returncode != 0:
            err = (ppm_proc.stderr or ppm_proc.stdout or "").strip()
            raise ExportError(f"pdftoppm failed (exit {ppm_proc.returncode}): {err or 'no output'}")

        pngs = sorted(tmp_path.glob("slide-*.png"), key=_pdftoppm_sort_key)

        if not pngs:
            raise ExportError(
                f"No page PNG files from pdftoppm for {pdf_path}. stderr: {(ppm_proc.stderr or '').strip()}"
            )

        written: list[Path] = []
        for i, src in enumerate(pngs, start=1):
            dest = images_dir / f"slide_{i:03d}.png"
            dest.write_bytes(src.read_bytes())
            written.append(dest)

    return written
