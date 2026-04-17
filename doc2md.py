#!/usr/bin/env python3
"""
doc2md.py — Convert documents to LLM-ready markdown using markitdown.

Usage:
    python3 scripts/doc2md.py <file_path> [--llm] [--preview N]

Arguments:
    file_path       Path to the document to convert
    --llm           Enable LLM-enhanced conversion (for image-heavy PDFs/scans)
    --preview N     Print only first N characters of output (default: all)
"""

import argparse
import sys
import os
from pathlib import Path


def convert(file_path: str, use_llm: bool = False, preview: int | None = None) -> str:
    """Convert a document to markdown using markitdown."""
    try:
        from markitdown import MarkItDown
    except ImportError:
        print("Error: markitdown not installed. Run: pip install markitdown", file=sys.stderr)
        sys.exit(1)

    path = Path(file_path)
    if not path.exists():
        print(f"Error: File not found: {file_path}", file=sys.stderr)
        sys.exit(1)

    if not path.is_file():
        print(f"Error: Not a file: {file_path}", file=sys.stderr)
        sys.exit(1)

    try:
        if use_llm:
            # LLM-enhanced mode — useful for image-heavy PDFs, scanned docs
            try:
                import openai
                client = openai.OpenAI()
                md = MarkItDown(llm_client=client, llm_model="gpt-4o")
            except ImportError:
                print("Warning: openai package not available, falling back to non-LLM mode", file=sys.stderr)
                md = MarkItDown()
        else:
            md = MarkItDown()

        result = md.convert(str(path))
        markdown = result.text_content

        if not markdown or not markdown.strip():
            print(f"Warning: Conversion produced empty output for {path.name}", file=sys.stderr)
            return ""

        if preview is not None:
            return markdown[:preview]

        return markdown

    except Exception as e:
        print(f"Error: Conversion failed: {e}", file=sys.stderr)
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="Convert documents to LLM-ready markdown using markitdown"
    )
    parser.add_argument("file_path", help="Path to the document to convert")
    parser.add_argument(
        "--llm",
        action="store_true",
        help="Enable LLM-enhanced conversion (for image-heavy PDFs or scanned documents)",
    )
    parser.add_argument(
        "--preview",
        type=int,
        metavar="N",
        default=None,
        help="Print only first N characters of output",
    )

    args = parser.parse_args()

    markdown = convert(args.file_path, use_llm=args.llm, preview=args.preview)
    print(markdown, end="")


if __name__ == "__main__":
    main()
