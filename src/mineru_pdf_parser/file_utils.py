"""Filesystem helpers for input discovery and output storage."""

from __future__ import annotations

import hashlib
import os
import re
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import TypeVar

from .exceptions import MinerUError
from .models import PdfJob


T = TypeVar("T")


def read_token(token_file: Path) -> str:
    token = _read_token_file(token_file)
    if token:
        return token

    env_token = os.getenv("MINERU_API_TOKEN", "").strip()
    if env_token:
        return env_token

    if token_file.exists():
        raise MinerUError(
            f"Token file is empty: {token_file}. Set MINERU_API_TOKEN or put the token in the file."
        )
    raise MinerUError(
        f"Token file not found: {token_file}. Set MINERU_API_TOKEN or create the file."
    )


def _read_token_file(token_file: Path) -> str:
    try:
        lines = token_file.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return ""

    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            return line
        key, value = line.split("=", 1)
        normalized_key = key.strip().lower().replace("-", "_")
        if normalized_key in {"mineru_api_token", "token"} and value.strip():
            return value.strip()
    return ""


def discover_pdfs(input_dir: Path, selected_pdf_files: tuple[str, ...] = ()) -> list[Path]:
    if not input_dir.exists():
        raise MinerUError(f"Input directory not found: {input_dir}")
    if not input_dir.is_dir():
        raise MinerUError(f"Input path is not a directory: {input_dir}")

    if selected_pdf_files:
        return resolve_selected_pdfs(input_dir, selected_pdf_files)

    pdfs = sorted(
        path for path in input_dir.iterdir() if path.is_file() and path.suffix.lower() == ".pdf"
    )
    if not pdfs:
        raise MinerUError(f"No PDF files found in: {input_dir}")

    return pdfs


def resolve_selected_pdfs(input_dir: Path, selected_pdf_files: tuple[str, ...]) -> list[Path]:
    input_root = input_dir.resolve()
    selected_paths: list[Path] = []
    seen_paths: set[Path] = set()

    for selected_pdf_file in selected_pdf_files:
        if not selected_pdf_file:
            raise MinerUError("Selected PDF file name cannot be empty.")

        requested_path = Path(selected_pdf_file)
        candidate = requested_path if requested_path.is_absolute() else input_dir / requested_path
        resolved_candidate = candidate.resolve(strict=False)

        if not resolved_candidate.is_relative_to(input_root):
            raise MinerUError(f"Selected PDF must be inside input directory: {selected_pdf_file}")
        if not candidate.exists():
            raise MinerUError(f"Selected PDF file not found: {candidate}")
        if not candidate.is_file():
            raise MinerUError(f"Selected PDF path is not a file: {candidate}")
        if candidate.suffix.lower() != ".pdf":
            raise MinerUError(f"Selected file is not a PDF: {candidate}")

        resolved_existing_path = candidate.resolve()
        if resolved_existing_path in seen_paths:
            continue

        seen_paths.add(resolved_existing_path)
        selected_paths.append(candidate)

    return selected_paths


def build_jobs(pdf_paths: list[Path]) -> list[PdfJob]:
    return [PdfJob(path=path, data_id=make_data_id(path)) for path in pdf_paths]


def make_data_id(path: Path) -> str:
    digest = hashlib.sha1(str(path.resolve()).encode("utf-8")).hexdigest()[:12]
    safe_stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", path.stem).strip("._-")
    safe_stem = safe_stem[:80] or "document"
    return f"{safe_stem}-{digest}"


def chunked(items: list[T], size: int) -> list[list[T]]:
    if size < 1 or size > 50:
        raise MinerUError("Batch size must be between 1 and 50.")
    return [items[index : index + size] for index in range(0, len(items), size)]


def output_dir_for_pdf(base_dir: Path, file_name: str) -> Path:
    output_dir = base_dir / output_name_for_pdf(file_name)
    if output_dir.exists():
        raise MinerUError(f"Output directory already exists: {output_dir}")
    return output_dir


def output_name_for_pdf(file_name: str) -> str:
    stem = Path(Path(file_name).name).stem
    if not stem or stem in {".", ".."}:
        return "document"
    return stem


def download_file(url: str, destination: Path) -> None:
    try:
        with urllib.request.urlopen(url, timeout=300) as response:
            destination.write_bytes(response.read())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise MinerUError(f"Download failed for {url}: HTTP {exc.code} {detail}") from exc
    except urllib.error.URLError as exc:
        raise MinerUError(f"Download failed for {url}: {exc.reason}") from exc


def extract_zip(zip_path: Path, output_dir: Path) -> None:
    output_root = output_dir.resolve()
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.infolist():
            target_path = (output_dir / member.filename).resolve()
            if not target_path.is_relative_to(output_root):
                raise MinerUError(f"Unsafe zip member path: {member.filename}")
        archive.extractall(output_dir)
