"""Private, single-use converter. Always launch through doc2md.convert()."""

from importlib.util import find_spec
import re
import sys
from pathlib import Path
from typing import NoReturn

from doc2md import CONVERTERS, MAX_MEMORY_BYTES, MAX_OUTPUT_BYTES, ConversionError

MAX_COLUMNS = 65_536
MAX_XREF_OBJECTS = 100_000
AUTO_LLM_MIN_CHARS = 200


def limit_memory() -> None:
    """Apply the Linux address-space ceiling before importing native libraries."""
    if sys.platform == "linux":
        import resource

        soft, hard = resource.getrlimit(resource.RLIMIT_AS)
        limit = min(n for n in (soft, hard, MAX_MEMORY_BYTES) if n != resource.RLIM_INFINITY)
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))


def install_pdf_guards() -> None:
    """Limit parsed values inside this worker only, across both PDF extraction passes."""
    # Remember failures even when pdfplumber wraps them and tries a fallback.
    from markitdown._pdf_limits import pdf_budget
    from pdfminer.pdfdocument import PDFXRef, PDFXRefStream
    from pdfminer.pdftypes import PDFStream, resolve1

    original_filters = PDFStream.get_filters
    original_load = PDFXRefStream.load

    def checked_filters(stream):
        # pdfminer has resolved aliases, indirect dictionaries and filter lists
        # here. No decoder has run yet, including CCITT without a predictor.
        filters = original_filters(stream)
        for _, params in filters:
            if params is None:
                continue
            if not isinstance(params, dict):
                pdf_budget().fail("Invalid PDF filter parameters.")
            for key, maximum in (("Columns", MAX_COLUMNS), ("Colors", 32), ("BitsPerComponent", 16)):
                if key in params:
                    value = resolve1(params[key])
                    if type(value) is not int or not 1 <= value <= maximum:
                        pdf_budget().fail(f"PDF {key} outside the allowed range.")
        return filters

    def checked_load(xref, parser):
        original_load(xref, parser)
        # Without Index, pdfminer creates one range covering Size. Count all
        # pairs, including overlapping ones, before lookup or enumeration.
        size = xref.trailer["Size"]
        if type(size) is not int or not 1 <= size <= MAX_XREF_OBJECTS:
            pdf_budget().fail("PDF Size outside the allowed range.")
        total = 0
        for start, count in xref.ranges:
            if (type(start) is not int or type(count) is not int
                    or start < 0 or count < 0 or start + count > size):
                pdf_budget().fail("Invalid PDF Index range.")
            total += count
            if total > MAX_XREF_OBJECTS:
                pdf_budget().fail("PDF Index exceeds the object limit.")

    def reject_page_scan(xref):
        # In the pinned pdfminer this is used only for recovering a missing
        # or empty page tree. Refuse recovery for both kinds of cross-reference.
        pdf_budget().fail("PDF has no usable page tree.")

    PDFStream.get_filters = checked_filters
    PDFXRefStream.load = checked_load
    PDFXRefStream.get_objids = PDFXRef.get_objids = reject_page_scan


def clean_markdown(markdown: str) -> str:
    """Keep repeated rows and paragraphs in the download, even on adjacent pages."""
    markdown = markdown.replace("\r\n", "\n").replace("\r", "\n")
    markdown = markdown.replace("\f", "\n\n").replace("\u00a0", " ")
    markdown = "\n".join(line.rstrip() for line in markdown.split("\n"))
    return re.sub(r"\n{4,}", "\n\n\n", markdown).strip() + "\n"


def convert_document(path: Path, mode: str, model: str) -> str:
    from markitdown import StreamInfo, converters

    extension = path.suffix.lower()
    name = CONVERTERS[extension]
    if name == "PdfConverter":
        install_pdf_guards()
    if name == "AudioConverter":
        if mode != "audio":
            raise ConversionError("Audio requires explicit transcription consent.")
        if not find_spec("speech_recognition") or not find_spec("pydub"):
            raise ConversionError("Install the audio-transcription extras first.")
    if name == "ImageConverter" and mode == "local":
        raise ConversionError("Image descriptions require explicit --llm consent.")

    converter = getattr(converters, name)()
    info = StreamInfo(extension=extension, filename=path.name)

    def extract(with_llm: bool) -> str:
        options = {}
        if with_llm:
            from openai import OpenAI

            try:
                options = dict(llm_client=OpenAI(), llm_model=model)
            except Exception as exc:
                raise ConversionError("Check your OpenAI client configuration.") from exc
        source = sys.stdin.buffer
        source.seek(0)
        result = converter.convert(source, info, **options)
        return clean_markdown(result.text_content or "")

    # MarkItDown's native PDF reader does not use a model or provide OCR.
    supports_llm = name in ("ImageConverter", "PptxConverter")
    markdown = extract(mode == "llm" and supports_llm)
    if mode == "auto" and supports_llm and (
        name == "ImageConverter" or len(markdown.strip()) < AUTO_LLM_MIN_CHARS
    ):
        markdown = extract(True)
    if not markdown.strip():
        raise ConversionError("Conversion produced empty output. Check for scans or missing text.")
    return markdown


def main() -> None:
    try:
        limit_memory()
        from markitdown import ResourceLimitExceeded

        try:
            result = convert_document(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
        except ResourceLimitExceeded as exc:
            raise ConversionError(str(exc)) from exc
        data = result.encode("utf-8")
        if len(data) > MAX_OUTPUT_BYTES:
            raise ConversionError("Conversion exceeded the output limit.")
    except ConversionError as exc:
        report_error(str(exc))
    except ImportError:
        report_error("Install the packages in requirements.txt.")
    except MemoryError:
        report_error("Conversion exceeded the memory limit.")
    except Exception:
        # A parser traceback can contain the file contents or request credentials.
        report_error("Conversion failed. Check the file format and contents.")
    sys.stdout.buffer.write(data)


def report_error(message: str) -> NoReturn:
    sys.stdout.buffer.write(message.encode("utf-8")[:512])
    sys.exit(1)


if __name__ == "__main__":
    main()
