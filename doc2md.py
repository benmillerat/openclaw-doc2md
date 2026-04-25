#!/usr/bin/env python3
"""
doc2md.py — Convert documents to LLM-ready markdown using markitdown.

Usage:
    python3 doc2md.py <file_path> [--output OUT.md] [--llm | --auto-llm] [--preview N]

Arguments:
    file_path       Path to the document to convert
    --output PATH   Write markdown to PATH instead of stdout
    --llm           Use LLM-enhanced conversion immediately
    --auto-llm      Retry with LLM if normal conversion is empty or too short
    --preview N     Print only first N characters of output
"""

import argparse
import re
import sys
from pathlib import Path


SUPPORTED_EXTENSIONS = {
    ".csv",
    ".doc",
    ".docx",
    ".epub",
    ".gif",
    ".htm",
    ".html",
    ".jpeg",
    ".jpg",
    ".json",
    ".mp3",
    ".pdf",
    ".png",
    ".ppt",
    ".pptx",
    ".wav",
    ".webp",
    ".xls",
    ".xlsx",
    ".xml",
}
LLM_RECOMMENDED_EXTENSIONS = {".gif", ".jpeg", ".jpg", ".mp3", ".png", ".wav", ".webp"}

DEFAULT_MAX_BYTES = 50 * 1024 * 1024
AUTO_LLM_MIN_CHARS = 200


class ConversionError(Exception):
    """Raised for user-facing conversion failures."""


def clean_markdown(markdown: str) -> str:
    """Normalize common markdown noise without changing document meaning."""
    markdown = markdown.replace("\r\n", "\n").replace("\r", "\n")
    markdown = "\n".join(line.rstrip() for line in markdown.split("\n"))
    markdown = re.sub(r"\n{4,}", "\n\n\n", markdown)
    return markdown.strip() + "\n"


def build_converter(use_llm: bool, llm_model: str):
    try:
        from markitdown import MarkItDown
    except ImportError:
        raise ConversionError(
            "markitdown is not installed. Run: python3 -m pip install markitdown"
        ) from None

    if not use_llm:
        return MarkItDown()

    try:
        import openai
    except ImportError:
        raise ConversionError(
            "LLM mode requires the openai package. Run: python3 -m pip install openai"
        ) from None

    try:
        client = openai.OpenAI()
    except Exception as exc:
        raise ConversionError(f"Could not initialize OpenAI client for LLM mode: {exc}") from exc

    return MarkItDown(llm_client=client, llm_model=llm_model)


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
        mb = max_bytes // (1024 * 1024)
        raise ConversionError(f"File is too large for conversion (>{mb}MB)")


def convert_once(path: Path, use_llm: bool, llm_model: str) -> str:
    md = build_converter(use_llm=use_llm, llm_model=llm_model)
    try:
        result = md.convert(str(path))
    except Exception as exc:
        mode = "LLM" if use_llm else "standard"
        raise ConversionError(f"{mode} conversion failed: {exc}") from exc

    return clean_markdown(result.text_content or "")


def convert(
    file_path: str,
    use_llm: bool = False,
    auto_llm: bool = False,
    llm_model: str = "gpt-4o",
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> str:
    """Convert a document to markdown using markitdown."""
    path = Path(file_path)
    validate_input(path, max_bytes=max_bytes)

    markdown = convert_once(path, use_llm=use_llm, llm_model=llm_model)
    should_retry = auto_llm and not use_llm and (
        len(markdown.strip()) < AUTO_LLM_MIN_CHARS
        or path.suffix.lower() in LLM_RECOMMENDED_EXTENSIONS
    )
    if should_retry:
        print("Standard conversion was empty or very short; retrying with LLM mode.", file=sys.stderr)
        markdown = convert_once(path, use_llm=True, llm_model=llm_model)

    if not markdown.strip():
        raise ConversionError(
            "Conversion produced empty output. The file may be encrypted, corrupted, or image-only."
        )

    return markdown


def main():
    parser = argparse.ArgumentParser(
        description="Convert documents to LLM-ready markdown using markitdown"
    )
    parser.add_argument("file_path", help="Path to the document to convert")
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        default=None,
        help="Write markdown to this path instead of stdout",
    )
    llm_group = parser.add_mutually_exclusive_group()
    llm_group.add_argument(
        "--llm",
        action="store_true",
        help="Use LLM-enhanced conversion immediately",
    )
    llm_group.add_argument(
        "--auto-llm",
        action="store_true",
        help="Retry with LLM mode if standard conversion is empty or very short",
    )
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
        help="Print only first N characters of output",
    )

    args = parser.parse_args()

    try:
        markdown = convert(
            args.file_path,
            use_llm=args.llm,
            auto_llm=args.auto_llm,
            llm_model=args.llm_model,
            max_bytes=args.max_bytes,
        )
    except ConversionError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(markdown, encoding="utf-8")
        if args.preview is not None:
            print(markdown[: args.preview], end="")
    else:
        if args.preview is not None:
            markdown = markdown[: args.preview]
        print(markdown, end="")


if __name__ == "__main__":
    main()
