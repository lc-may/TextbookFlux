"""MinerU precise parsing API client."""

from __future__ import annotations

import http.client
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from .exceptions import MinerUError
from .models import ExtractResult, ParserOptions, PdfJob


API_BASE_URL = "https://mineru.net/api/v4"
DONE_STATES = {"done", "failed"}
RUNNING_STATES = {"waiting-file", "pending", "running", "converting"}
LOGGER = logging.getLogger(__name__)


class MinerUClient:
    def __init__(self, token: str, api_base_url: str = API_BASE_URL) -> None:
        self._token = token
        self._api_base_url = api_base_url.rstrip("/")

    def create_batch(self, jobs: list[PdfJob], options: ParserOptions) -> tuple[str, list[str]]:
        payload = {
            "files": [
                {
                    "name": job.path.name,
                    "data_id": job.data_id,
                    "is_ocr": options.is_ocr,
                }
                for job in jobs
            ],
            "model_version": options.model_version,
            "language": options.language,
            "enable_formula": options.enable_formula,
            "enable_table": options.enable_table,
        }
        if options.extra_formats:
            payload["extra_formats"] = list(options.extra_formats)

        result = self._request_json("POST", f"{self._api_base_url}/file-urls/batch", payload=payload)
        data = result["data"]
        batch_id = data["batch_id"]
        file_urls = data["file_urls"]

        if len(file_urls) != len(jobs):
            raise MinerUError(
                f"MinerU returned {len(file_urls)} upload URLs for {len(jobs)} files."
            )

        LOGGER.info("Created batch %s for %d file(s).", batch_id, len(jobs))
        return batch_id, file_urls

    def upload_file(self, file_path: Path, upload_url: str) -> None:
        parsed_url = urllib.parse.urlsplit(upload_url)
        if parsed_url.scheme != "https":
            raise MinerUError(f"Upload URL must use HTTPS: {parsed_url.scheme}")

        path = parsed_url.path or "/"
        path_with_query = urllib.parse.urlunsplit(("", "", path, parsed_url.query, ""))
        file_data = file_path.read_bytes()
        connection = http.client.HTTPSConnection(parsed_url.netloc, timeout=300)

        try:
            connection.putrequest("PUT", path_with_query, skip_host=True, skip_accept_encoding=True)
            connection.putheader("Host", parsed_url.netloc)
            connection.putheader("Content-Length", str(len(file_data)))
            connection.endheaders(file_data)
            response = connection.getresponse()
            response_body = response.read().decode("utf-8", errors="replace")
            status = response.status
        except OSError as exc:
            raise MinerUError(f"Upload failed for {file_path.name}: {exc}") from exc
        finally:
            connection.close()

        if status not in (200, 201):
            raise MinerUError(f"Upload failed for {file_path.name}: HTTP {status} {response_body}")

        LOGGER.info("Uploaded %s.", file_path.name)

    def poll_batch(
        self,
        batch_id: str,
        expected_results: int,
        timeout_seconds: float,
        poll_interval: float,
    ) -> list[ExtractResult]:
        start = time.monotonic()
        url = f"{self._api_base_url}/extract-results/batch/{batch_id}"

        while True:
            result = self._request_json("GET", url)
            raw_results = result.get("data", {}).get("extract_result", [])
            extract_results = [_parse_extract_result(raw) for raw in raw_results]

            states = [item.state for item in extract_results]
            LOGGER.info("Batch %s states: %s", batch_id, ", ".join(states) or "no results yet")

            if len(extract_results) >= expected_results and all(
                state in DONE_STATES for state in states
            ):
                return extract_results

            unknown_states = sorted(set(states) - DONE_STATES - RUNNING_STATES)
            if unknown_states:
                LOGGER.warning(
                    "Batch %s returned unknown state(s): %s",
                    batch_id,
                    ", ".join(unknown_states),
                )

            elapsed = time.monotonic() - start
            if elapsed >= timeout_seconds:
                raise MinerUError(f"Timed out waiting for batch {batch_id}.")

            time.sleep(poll_interval)

    def _request_json(
        self,
        method: str,
        url: str,
        payload: dict[str, Any] | None = None,
        timeout: float = 60.0,
    ) -> dict[str, Any]:
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(url, data=body, method=method, headers=self._headers())

        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                response_body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise MinerUError(f"HTTP {exc.code} from {url}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise MinerUError(f"Request failed for {url}: {exc.reason}") from exc

        try:
            result = json.loads(response_body)
        except json.JSONDecodeError as exc:
            raise MinerUError(f"Invalid JSON response from {url}: {response_body[:200]}") from exc

        if result.get("code") != 0:
            raise MinerUError(f"MinerU API error from {url}: {result.get('msg', result)}")

        return result

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
            "Accept": "*/*",
        }


def _parse_extract_result(raw: dict[str, Any]) -> ExtractResult:
    return ExtractResult(
        file_name=raw.get("file_name", ""),
        state=raw.get("state", ""),
        full_zip_url=raw.get("full_zip_url"),
        err_msg=raw.get("err_msg"),
        data_id=raw.get("data_id"),
    )
