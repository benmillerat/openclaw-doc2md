"""Regression tests use normal-sized values and lower limits, never stress files."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from markitdown import ResourceLimitExceeded
from pdfminer.pdfdocument import PDFXRef, PDFXRefStream
from pdfminer.pdfpage import PDFPage
from pdfminer.pdftypes import PDFStream
from pdfminer.psparser import LIT

import doc2md
import doc2md_job as job
import doc2md_worker as worker


def text_pdf() -> bytes:
    """One text page with a standard cross-reference stream and a real page tree."""
    text = b"BT /F1 12 Tf 10 50 Td (Hello Berlin) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 100] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(text), text),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    pdf = b"%PDF-1.5\n"
    entries = b"\x00\x00\x00\xff\xff"
    for number, body in enumerate(objects, 1):
        entries += b"\x01" + len(pdf).to_bytes(2, "big") + b"\x00\x00"
        pdf += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    offset = len(pdf)
    entries += b"\x01" + offset.to_bytes(2, "big") + b"\x00\x00"
    return pdf + (
        b"6 0 obj\n<< /Type /XRef /Size 7 /Root 1 0 R /W [1 2 2] /Length %d >>\n"
        b"stream\n%s\nendstream\nendobj\nstartxref\n%d\n%%%%EOF\n"
        % (len(entries), entries, offset)
    )


class TelegramJobs(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.workspace = Path(workspace.name).resolve()
        self.source = self.workspace / "input-Tim-Test---12345678-1234-1234-1234-123456789012.csv"
        self.source.write_text("City,Country\nBerlin,Germany\n")

    def stage(self):
        result = subprocess.run(
            [sys.executable, doc2md.__file__, "--telegram-job", "--preview", "8",
             "--", str(self.source)], cwd=self.workspace, capture_output=True,
            text=True, timeout=40, check=True,
        )
        file_line, receipt_line, label, preview = result.stdout.split("\n", 3)
        self.assertEqual(label, "Preview:")
        self.assertLessEqual(len(preview.rstrip()), 8)
        return Path(file_line.removeprefix("File: ")), receipt_line.removeprefix("Receipt: ")

    def test_finish_after_handoff_preserves_input_and_parallel_job(self):
        first, receipt = self.stage()
        second, other_receipt = self.stage()
        self.assertEqual(first.name, "Tim-Test.md")
        self.assertNotEqual(first.parent, second.parent)
        self.assertIn("Berlin", first.read_text())
        self.assertEqual(first.parent.stat().st_mode & 0o077, 0)
        for token in (receipt, receipt, other_receipt):
            self.assertTrue(second.is_file())
            subprocess.run([sys.executable, job.__file__, "--finish", token],
                           cwd=self.workspace, check=True, capture_output=True)
            self.assertFalse(first.parent.exists())
        self.assertFalse(second.parent.exists())
        self.assertTrue(self.source.exists())

    def test_interrupted_handoff_expires_only_its_own_file(self):
        path, receipt = self.stage()
        with patch.object(job, "job_root", return_value=path.parent.parent):
            job.expire_job(receipt, lifetime=0)
        self.assertFalse(path.parent.exists())
        self.assertTrue(self.source.exists())

    def test_cleanup_rejects_paths_and_leaves_other_files_alone(self):
        path, receipt = self.stage()
        with self.assertRaisesRegex(ValueError, "original workspace"):
            job.finish_job(receipt)
        extra = path.parent / "unrelated.md"
        extra.write_text("keep")
        with patch.object(job, "job_root", return_value=path.parent.parent):
            with self.assertRaises(ValueError):
                job.finish_job("../unrelated.md")
            with self.assertRaises(OSError):
                job.finish_job(receipt)
        self.assertFalse(path.exists())
        self.assertEqual(extra.read_text(), "keep")

    def test_scheduling_failure_never_publishes_or_leaves_markdown(self):
        root = self.workspace / "jobs"
        with patch.object(job, "job_root", return_value=root), patch.object(
            job.subprocess, "Popen", side_effect=OSError("cannot start expiry")
        ), self.assertRaises(OSError):
            job.stage_output(self.source, "test")
        self.assertEqual(list(root.iterdir()), [])


class PdfLimits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Restore the parser methods after these in-process unit tests.
        for owner, method in ((PDFStream, "get_filters"), (PDFXRefStream, "load"),
                              (PDFXRefStream, "get_objids"), (PDFXRef, "get_objids")):
            cls.addClassCleanup(setattr, owner, method, getattr(owner, method))
        worker.install_pdf_guards()

    @patch.object(worker, "MAX_COLUMNS", 8)
    def test_ccitt_stops_before_decoder_even_without_predictor(self):
        for attrs in (
            {"Filter": LIT("CCITTFaxDecode"), "DecodeParms": {"K": -1, "Columns": 9}},
            {"F": [LIT("CCF")], "DP": [{"K": -1, "Columns": 9}]},
        ):
            with self.subTest(attrs=attrs), patch("pdfminer.pdftypes.ccittfaxdecode") as decoder:
                with self.assertRaisesRegex(ResourceLimitExceeded, "Columns"):
                    PDFStream(attrs, b"").get_data()
                decoder.assert_not_called()

    @patch.object(worker, "MAX_COLUMNS", 8)
    def test_predictors_share_the_same_boundary(self):
        for predictor in (2, 12):
            params = {"Predictor": predictor, "Columns": 8}
            stream = PDFStream({"Filter": LIT("FlateDecode"), "DecodeParms": params}, b"")
            self.assertTrue(stream.get_filters())
            params["Columns"] = 9
            with self.assertRaisesRegex(ResourceLimitExceeded, "Columns"):
                stream.get_filters()

    @patch.object(worker, "MAX_XREF_OBJECTS", 8)
    def test_index_size_and_total_are_checked_at_load(self):
        for fields, reason in (
            ({"Size": 9}, "Size"),
            ({"Size": 8, "Index": [0, 9]}, "Index"),
            ({"Size": 8, "Index": [0, 5, 0, 4]}, "Index"),
            ({"Size": 8, "Index": [0, -1]}, "Index"),
        ):
            parser = Mock()
            parser.nexttoken.return_value = (0, None)
            stream = PDFStream({"Type": LIT("XRef"), "W": [1, 2, 2], **fields}, b"")
            parser.nextobject.return_value = (0, stream)
            with self.subTest(fields=fields), self.assertRaisesRegex(ResourceLimitExceeded, reason):
                PDFXRefStream().load(parser)

    def test_absent_pages_never_start_object_enumeration(self):
        for xref in (PDFXRef(), PDFXRefStream()):
            doc = Mock(catalog={}, xrefs=[xref])
            with self.assertRaisesRegex(ResourceLimitExceeded, "page tree"):
                list(PDFPage.create_pages(doc))

    @patch.object(worker, "MAX_XREF_OBJECTS", 6)
    def test_real_parser_preserves_limit_failure_across_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "example.pdf"
            path.write_bytes(text_pdf())
            from markitdown import StreamInfo
            from markitdown.converters import PdfConverter
            with path.open("rb") as source, self.assertRaisesRegex(ResourceLimitExceeded, "Size"):
                PdfConverter().convert(source, StreamInfo(extension=".pdf"))


class Conversion(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_real_pdf_works_without_api_key(self):
        source = self.folder / "example.PDF"
        source.write_bytes(text_pdf())
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            self.assertEqual(doc2md.convert(str(source)).strip(), "Hello Berlin")

    def test_cli_writes_full_private_csv_result_and_bounded_preview(self):
        source = self.folder / "input.csv"
        source.write_text("Name,City\nBen,Berlin\n")
        target = self.folder / "new" / "result.md"
        result = subprocess.run(
            [sys.executable, doc2md.__file__, str(source), "-o", str(target), "--preview", "7"],
            capture_output=True, text=True, timeout=40, check=True,
        )
        self.assertIn("Berlin", target.read_text())
        self.assertLessEqual(len(result.stdout), 7)
        self.assertEqual(target.stat().st_mode & 0o077, 0)

    def test_spreadsheet_support_is_installed(self):
        from openpyxl import Workbook

        source = self.folder / "cities.xlsx"
        workbook = Workbook()
        workbook.active.append(["City"])
        workbook.active.append(["Berlin"])
        workbook.save(source)
        self.assertIn("Berlin", doc2md.convert(str(source)))

    def test_renamed_pdf_cannot_select_pdf_parser(self):
        # Stop before a text reader could echo the raw bytes into a chat.
        source = self.folder / "data.json"
        source.write_bytes(text_pdf())
        with self.assertRaisesRegex(doc2md.ConversionError, "extension"):
            doc2md.convert(str(source))

    def test_no_external_image_calls_without_consent(self):
        source = self.folder / "photo.jpg"
        source.write_bytes(b"placeholder")
        with self.assertRaisesRegex(doc2md.ConversionError, "consent"):
            doc2md.convert(str(source))

    def test_api_also_limits_output_read_from_worker(self):
        source = self.folder / "data.json"
        source.write_text('{"city":"Berlin"}')
        with patch.object(doc2md, "MAX_OUTPUT_BYTES", 5):
            with self.assertRaisesRegex(doc2md.ConversionError, "output limit"):
                doc2md.convert(str(source))

    def test_existing_output_and_symlink_are_untouched(self):
        original = self.folder / "a.md"
        original.write_text("private")
        link = self.folder / "link.md"
        link.symlink_to(original)
        for target in (original, link):
            with self.assertRaises(doc2md.ConversionError):
                doc2md.write_output(target, "new")
        self.assertEqual(original.read_text(), "private")

    def test_audio_requires_separate_consent_and_size_is_checked_first(self):
        source = self.folder / "sample.wav"
        source.write_bytes(b"test")
        with patch("doc2md.subprocess.Popen") as launch:
            with self.assertRaisesRegex(doc2md.ConversionError, "transcribe"):
                doc2md.convert(str(source), use_llm=True)
            with self.assertRaisesRegex(doc2md.ConversionError, "large"):
                doc2md.convert(str(source), max_bytes=3)
            launch.assert_not_called()

    def test_download_preserves_repetition_and_multiline_content(self):
        text = "These materials are © Example\nData\nData\nCopying is strictly prohibited.\n"
        self.assertEqual(worker.clean_markdown(text), text)

    def check_worker_stopped(self, reason):
        # A sleeping Python process exercises real termination without a heavy PDF.
        with subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"],
                              start_new_session=True) as process:
            with self.assertRaisesRegex(doc2md.ConversionError, reason):
                doc2md.wait_for_worker(process)
            self.assertIsNotNone(process.poll())

    @patch.object(doc2md, "TIMEOUT_SECONDS", 0.1)
    def test_deadline_kills_and_reaps_worker(self):
        self.check_worker_stopped("timed out")

    @unittest.skipUnless(sys.platform == "darwin", "macOS resident memory monitor")
    @patch.object(doc2md, "MAX_MEMORY_BYTES", 1)
    def test_memory_monitor_stops_worker(self):
        self.check_worker_stopped("memory")

    @unittest.skipUnless(sys.platform == "linux", "Linux address-space limit")
    def test_linux_hard_memory_limit_in_child_only(self):
        subprocess.run([sys.executable, "-c", """
import resource, doc2md_worker as worker
worker.limit_memory()
soft, hard = resource.getrlimit(resource.RLIMIT_AS)
assert 0 < soft == hard <= worker.MAX_MEMORY_BYTES
"""], check=True)


if __name__ == "__main__":
    unittest.main()
