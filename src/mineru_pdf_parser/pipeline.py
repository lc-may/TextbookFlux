"""Batch orchestration for parsing PDFs with MinerU."""

from __future__ import annotations

import logging

from .client import MinerUClient
from .file_utils import (
    build_jobs,
    chunked,
    discover_pdfs,
    download_file,
    extract_zip,
    output_dir_for_pdf,
    read_token,
)
from .models import ExtractResult, ParserOptions, PdfJob


LOGGER = logging.getLogger(__name__)


def run(options: ParserOptions) -> int:
    token = read_token(options.token_file)
    pdf_paths = discover_pdfs(options.input_dir, options.pdf_files)
    options.output_dir.mkdir(parents=True, exist_ok=True)

    jobs = build_jobs(pdf_paths)
    client = MinerUClient(token)
    LOGGER.info("Found %d PDF file(s).", len(jobs))

    failures = 0
    for index, batch_jobs in enumerate(chunked(jobs, options.batch_size), start=1):
        LOGGER.info("Processing batch %d with %d file(s).", index, len(batch_jobs))
        failures += process_batch(client, batch_jobs, options)

    if failures:
        LOGGER.error("Completed with %d failed file(s).", failures)
        return 1

    LOGGER.info("All PDF files were parsed successfully.")
    return 0


def process_batch(client: MinerUClient, jobs: list[PdfJob], options: ParserOptions) -> int:
    batch_id, upload_urls = client.create_batch(jobs, options)
    jobs_by_data_id = {job.data_id: job for job in jobs}

    for job, upload_url in zip(jobs, upload_urls, strict=True):
        client.upload_file(job.path, upload_url)

    results = client.poll_batch(
        batch_id=batch_id,
        expected_results=len(jobs),
        timeout_seconds=options.timeout,
        poll_interval=options.poll_interval,
    )

    failures = 0
    for result in results:
        if not save_result(result, options, jobs_by_data_id):
            failures += 1
    return failures


def save_result(
    result: ExtractResult,
    options: ParserOptions,
    jobs_by_data_id: dict[str, PdfJob],
) -> bool:
    source_job = jobs_by_data_id.get(result.data_id or "")
    display_name = (
        source_job.path.name if source_job else result.file_name or result.data_id or "unknown file"
    )

    if result.state == "failed":
        LOGGER.error(
            "Parsing failed for %s: %s",
            display_name,
            result.err_msg or "unknown error",
        )
        return False

    if not result.full_zip_url:
        LOGGER.error("Missing full_zip_url for %s.", display_name)
        return False

    source_file_name = source_job.path.name if source_job else result.file_name
    if not source_file_name:
        LOGGER.error("Missing source file name for %s.", result.data_id or "unknown file")
        return False

    file_output_dir = output_dir_for_pdf(options.output_dir, source_file_name)
    file_output_dir.mkdir(parents=True, exist_ok=False)
    zip_path = file_output_dir / "mineru_result.zip"

    LOGGER.info("Downloading result for %s.", display_name)
    download_file(result.full_zip_url, zip_path)
    extract_zip(zip_path, file_output_dir)
    LOGGER.info("Saved result to %s.", file_output_dir)
    return True
