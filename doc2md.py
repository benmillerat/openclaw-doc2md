#!/usr/bin/env python3
"""Convert a local document in a time- and memory-limited subprocess."""

import argparse
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path


# Use exactly one converter per file. Content sniffing must not silently route
# a renamed attachment to the PDF, archive or speech service.
CONVERTERS = {
    ".csv": "CsvConverter",
    ".docx": "DocxConverter",
    ".epub": "EpubConverter",
    ".htm": "HtmlConverter",
    ".html": "HtmlConverter",
    ".json": "PlainTextConverter",
    ".pdf": "PdfConverter",
    ".pptx": "PptxConverter",
    ".xls": "XlsConverter",
    ".xlsx": "XlsxConverter",
    ".xml": "PlainTextConverter",
    **dict.fromkeys((".gif", ".jpeg", ".jpg", ".png", ".webp"), "ImageConverter"),
    **dict.fromkeys((".mp3", ".wav"), "AudioConverter"),
}
SUPPORTED_EXTENSIONS = CONVERTERS.keys()
TIMEOUT_SECONDS = 30
MAX_MEMORY_BYTES = 1024 * 1024 * 1024
MAX_OUTPUT_BYTES = 32 * 1024 * 1024
DEFAULT_MAX_BYTES = 50 * 1024 * 1024
DEFAULT_USE_LLM = False
MAX_PREVIEW_CHARS = 700

PDF_PREVIEW_START_MARKERS = [
    "Table of Contents",
    "INTRODUCTION",
    "CHAPTER 1",
    "Introduction",
]


class ConversionError(Exception):
    """Raised for user-facing conversion failures."""


def smart_preview(markdown: str, max_chars: int = MAX_PREVIEW_CHARS) -> str:
    """Prefer a meaningful excerpt over a raw first-N-characters slice."""
    text = markdown.strip()
    if len(text) <= max_chars:
        return text

    start = 0
    for marker in PDF_PREVIEW_START_MARKERS:
        idx = text.find(marker)
        if idx != -1:
            start = idx
            break

    if max_chars < 5:
        return text[:max(0, max_chars)]
    prefix = "…\n" if start else ""
    available = max_chars - len(prefix)
    suffix = "\n…" if len(text) - start > available else ""
    snippet = text[start : start + available - len(suffix)].strip()
    return prefix + snippet + suffix


def validate_input(path: Path, max_bytes: int) -> None:
    if not path.exists():
        raise ConversionError(f"File not found: {path}")

    if not path.is_file():
        raise ConversionError(f"Not a file: {path}")

    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        supported = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise ConversionError(f"Unsupported file type '{path.suffix}'. Supported: {supported}")

    size = path.stat().st_size
    if size > max_bytes:
        raise ConversionError(f"File is too large for conversion (limit {max_bytes:,} bytes).")


def wait_for_worker(process: subprocess.Popen) -> None:
    """Enforce one deadline across imports, conversion, cleanup and any retry."""
    deadline = time.monotonic() + TIMEOUT_SECONDS
    try:
        if sys.platform == "darwin":
            # macOS does not reliably enforce RLIMIT_AS. Watch resident memory
            # from outside the worker, even when native code blocks Python.
            import psutil

            try:
                worker = psutil.Process(process.pid)
                while process.poll() is None:
                    if worker.memory_info().rss > MAX_MEMORY_BYTES:
                        raise ConversionError("Conversion exceeded the memory limit.")
                    if time.monotonic() >= deadline:
                        raise ConversionError("Conversion timed out.")
                    time.sleep(0.05)
            except psutil.NoSuchProcess:
                pass
            except psutil.Error as exc:
                raise ConversionError("Cannot monitor worker memory.") from exc
        process.wait(timeout=max(0, deadline - time.monotonic()))
    except subprocess.TimeoutExpired as exc:
        raise ConversionError("Conversion timed out.") from exc
    except ImportError as exc:
        raise ConversionError("Install requirements.txt to monitor worker memory.") from exc
    finally:
        if process.poll() is None:
            # Also stop helpers such as audio decoders. This group is ours alone.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()


def convert(
    file_path: str,
    use_llm: bool = DEFAULT_USE_LLM,
    auto_llm: bool = False,
    llm_model: str = "gpt-4o",
    max_bytes: int = DEFAULT_MAX_BYTES,
    transcribe: bool = False,
) -> str:
    """Keep the CLI and Python callers behind the same resource limits."""
    path = Path(file_path)
    validate_input(path, max_bytes=max_bytes)
    if sys.platform not in ("linux", "darwin"):
        raise ConversionError("Resource-limited conversion requires Linux or macOS.")
    is_audio = CONVERTERS[path.suffix.lower()] == "AudioConverter"
    if is_audio and not transcribe:
        raise ConversionError("WAV/MP3 require --transcribe (sends audio to Google).")
    if transcribe and not is_audio:
        raise ConversionError("--transcribe only accepts WAV and MP3 files.")

    mode = "local"
    if transcribe:
        mode = "audio"
    elif use_llm:
        mode = "llm"
    elif auto_llm:
        mode = "auto"
    worker = Path(__file__).with_name("doc2md_worker.py")
    # Keep numeric libraries from reserving a thread pool per CPU inside the limit.
    env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
    # Reuse the same open file for retries, even if the path changes meanwhile.
    with path.open("rb", buffering=0) as source, tempfile.TemporaryFile() as output:
        if os.fstat(source.fileno()).st_size > max_bytes:
            raise ConversionError("File is too large for conversion.")
        # Do not echo a mislabeled PDF as raw text or send it as an image.
        prefix = source.read(1024).removeprefix(b"\xef\xbb\xbf").lstrip()
        source.seek(0)
        if path.suffix.lower() != ".pdf" and prefix.startswith(b"%PDF-"):
            raise ConversionError("PDF content does not match the file extension.")
        with subprocess.Popen(
            [sys.executable, str(worker), str(path), mode, llm_model],
            stdin=source, stdout=output, stderr=subprocess.DEVNULL,
            start_new_session=True, env=env,
        ) as process:
            wait_for_worker(process)
        output.seek(0)
        if process.returncode:
            detail = output.read(512).decode("utf-8", errors="replace")
            raise ConversionError(detail or "Conversion worker stopped unexpectedly.")
        data = output.read(MAX_OUTPUT_BYTES + 1)
        if len(data) > MAX_OUTPUT_BYTES:
            raise ConversionError("Conversion exceeded the output limit.")
        return data.decode("utf-8")


def write_output(path: Path, markdown: str) -> None:
    """Exclusive creation protects the input, prior results and symlink targets."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise ConversionError("Output already exists. Choose a new path.") from exc
    with os.fdopen(descriptor, "w", encoding="utf-8") as output:
        output.write(markdown)


def main():
    parser = argparse.ArgumentParser(
        description="Convert documents to LLM-ready markdown using markitdown"
    )
    parser.add_argument("file_path", help="Path to the document to convert")
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument(
        "--telegram-job",
        action="store_true",
        help="Stage Markdown for Telegram in the current workspace for up to five minutes",
    )
    destination.add_argument(
        "--output",
        "-o",
        type=Path,
        default=None,
        help="Create a new Markdown file at this path",
    )
    llm_group = parser.add_mutually_exclusive_group()
    llm_group.add_argument(
        "--llm",
        dest="llm_mode",
        action="store_const",
        const="llm",
        help="Use LLM-enhanced conversion immediately",
    )
    llm_group.add_argument(
        "--auto-llm",
        dest="llm_mode",
        action="store_const",
        const="auto",
        help="Retry with LLM mode if standard conversion is empty or very short",
    )
    llm_group.add_argument(
        "--no-llm",
        dest="llm_mode",
        action="store_const",
        const="none",
        help="Use local conversion (default)",
    )
    llm_group.add_argument(
        "--transcribe", dest="llm_mode", action="store_const", const="audio",
        help="Send WAV/MP3 to Google speech recognition (requires audio extras)",
    )
    parser.set_defaults(llm_mode="none")
    parser.add_argument(
        "--llm-model",
        default="gpt-4o",
        help="LLM model name to pass to markitdown (default: gpt-4o)",
    )
    parser.add_argument(
        "--max-bytes",
        type=int,
        default=DEFAULT_MAX_BYTES,
        help="Maximum input file size in bytes (default: 52428800)",
    )
    parser.add_argument(
        "--preview",
        type=int,
        metavar="N",
        default=None,
        help="Print an excerpt of at most N characters",
    )

    args = parser.parse_args()

    try:
        markdown = convert(
            args.file_path,
            use_llm=args.llm_mode == "llm",
            auto_llm=args.llm_mode == "auto",
            llm_model=args.llm_model,
            max_bytes=args.max_bytes,
            transcribe=args.llm_mode == "audio",
        )
        if args.telegram_job:
            from doc2md_job import stage_output

            path, receipt = stage_output(Path(args.file_path), markdown)
            print(f"File: {path}\nReceipt: {receipt}")
            print("Preview:")
            print(smart_preview(markdown, args.preview if args.preview is not None else MAX_PREVIEW_CHARS))
            return
        if args.output is not None:
            write_output(args.output, markdown)
        if args.preview is not None:
            print(smart_preview(markdown, args.preview), end="")
        elif args.output is None:
            print(markdown, end="")
    except (ConversionError, OSError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
