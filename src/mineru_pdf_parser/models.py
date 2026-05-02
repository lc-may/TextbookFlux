"""Data models used by the MinerU PDF parser."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ParserOptions:
    input_dir: Path
    output_dir: Path
    pdf_files: tuple[str, ...]
    token_file: Path
    model_version: str
    language: str
    extra_formats: tuple[str, ...]
    batch_size: int
    poll_interval: float
    timeout: float
    enable_formula: bool
    enable_table: bool
    is_ocr: bool
    log_level: str


@dataclass(frozen=True)
class PdfJob:
    path: Path
    data_id: str


@dataclass
class ExtractResult:
    file_name: str
    state: str
    full_zip_url: str | None = None
    err_msg: str | None = None
    data_id: str | None = None
