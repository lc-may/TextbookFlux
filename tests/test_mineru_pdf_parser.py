from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mineru_pdf_parser.cli import parse_args
from mineru_pdf_parser.exceptions import MinerUError
from mineru_pdf_parser.file_utils import discover_pdfs, output_dir_for_pdf, read_token
from mineru_pdf_parser.models import ExtractResult, ParserOptions, PdfJob
from mineru_pdf_parser.pipeline import save_result


class MinerUPdfParserTests(unittest.TestCase):
    def test_parse_args_accepts_repeated_pdf_file_options(self) -> None:
        options = parse_args(
            [
                "--input-dir",
                "pdf",
                "--pdf-file",
                "document_2.pdf",
                "--pdf-file",
                "nested/document_3.pdf",
                "--output-dir",
                "out",
            ]
        )

        self.assertEqual(options.pdf_files, ("document_2.pdf", "nested/document_3.pdf"))

    def test_discover_pdfs_returns_all_pdfs_when_no_selection_is_provided(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            input_dir = Path(temp_dir)
            (input_dir / "b.pdf").write_bytes(b"pdf")
            (input_dir / "a.PDF").write_bytes(b"pdf")
            (input_dir / "notes.txt").write_text("skip", encoding="utf-8")

            pdfs = discover_pdfs(input_dir)

        self.assertEqual([path.name for path in pdfs], ["a.PDF", "b.pdf"])

    def test_discover_pdfs_returns_selected_pdfs_in_cli_order(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            input_dir = Path(temp_dir)
            (input_dir / "a.pdf").write_bytes(b"pdf")
            (input_dir / "b.pdf").write_bytes(b"pdf")

            pdfs = discover_pdfs(input_dir, ("b.pdf", "a.pdf"))

        self.assertEqual([path.name for path in pdfs], ["b.pdf", "a.pdf"])

    def test_discover_pdfs_rejects_missing_selected_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            input_dir = Path(temp_dir)

            with self.assertRaisesRegex(MinerUError, "not found"):
                discover_pdfs(input_dir, ("missing.pdf",))

    def test_discover_pdfs_rejects_selected_non_pdf_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            input_dir = Path(temp_dir)
            (input_dir / "notes.txt").write_text("skip", encoding="utf-8")

            with self.assertRaisesRegex(MinerUError, "not a PDF"):
                discover_pdfs(input_dir, ("notes.txt",))

    def test_discover_pdfs_rejects_paths_outside_input_dir(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root_dir = Path(temp_dir)
            input_dir = root_dir / "pdf"
            input_dir.mkdir()
            (root_dir / "outside.pdf").write_bytes(b"pdf")

            with self.assertRaisesRegex(MinerUError, "inside input directory"):
                discover_pdfs(input_dir, ("../outside.pdf",))

    def test_output_dir_for_pdf_uses_pdf_stem_and_rejects_existing_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            target = output_dir_for_pdf(output_dir, "中国 历史.pdf")
            self.assertEqual(target, output_dir / "中国 历史")

            target.mkdir()
            with self.assertRaisesRegex(MinerUError, "already exists"):
                output_dir_for_pdf(output_dir, "中国 历史.pdf")

    def test_read_token_reads_plain_token_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            token_file = Path(temp_dir) / ".mineru_token"
            token_file.write_text("plain-token\n", encoding="utf-8")

            self.assertEqual(read_token(token_file), "plain-token")

    def test_read_token_reads_key_value_token_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            token_file = Path(temp_dir) / ".mineru_token"
            token_file.write_text(
                "# tracked template\nMINERU_API_TOKEN=token-from-file\n",
                encoding="utf-8",
            )

            self.assertEqual(read_token(token_file), "token-from-file")

    def test_read_token_falls_back_to_environment_when_file_has_no_secret(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            token_file = Path(temp_dir) / ".mineru_token"
            token_file.write_text(
                "# tracked template\nMINERU_API_TOKEN=\n",
                encoding="utf-8",
            )

            with patch.dict("os.environ", {"MINERU_API_TOKEN": "token-from-env"}, clear=False):
                self.assertEqual(read_token(token_file), "token-from-env")

    def test_read_token_raises_when_file_missing_and_environment_is_empty(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            token_file = Path(temp_dir) / ".mineru_token"

            with patch.dict("os.environ", {"MINERU_API_TOKEN": ""}, clear=False):
                with self.assertRaisesRegex(MinerUError, "Token file not found"):
                    read_token(token_file)

    def test_save_result_uses_local_pdf_name_for_output_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            options = ParserOptions(
                input_dir=Path("pdf"),
                output_dir=output_dir,
                pdf_files=("local-name.pdf",),
                token_file=Path(".mineru_token"),
                model_version="vlm",
                language="ch",
                extra_formats=(),
                batch_size=50,
                poll_interval=5.0,
                timeout=1800.0,
                enable_formula=True,
                enable_table=True,
                is_ocr=False,
                log_level="INFO",
            )
            job = PdfJob(path=Path("pdf/local-name.pdf"), data_id="job-1")
            result = ExtractResult(
                file_name="mineru-returned-name.pdf",
                state="done",
                full_zip_url="https://example.test/result.zip",
                data_id="job-1",
            )

            with (
                patch("mineru_pdf_parser.pipeline.download_file") as download_file,
                patch("mineru_pdf_parser.pipeline.extract_zip") as extract_zip,
            ):
                self.assertTrue(save_result(result, options, {"job-1": job}))

            self.assertTrue((output_dir / "local-name").is_dir())
            self.assertFalse((output_dir / "mineru-returned-name").exists())
            download_file.assert_called_once_with(
                "https://example.test/result.zip",
                output_dir / "local-name" / "mineru_result.zip",
            )
            extract_zip.assert_called_once_with(
                output_dir / "local-name" / "mineru_result.zip",
                output_dir / "local-name",
            )


if __name__ == "__main__":
    unittest.main()
