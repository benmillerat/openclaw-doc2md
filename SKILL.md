---
name: doc2md
description: >
  Convert documents to LLM-ready markdown. Trigger when User sends a file/document
  attachment in Telegram (PDF, DOCX, XLSX, PPTX, HTML, images, etc.). Downloads the
  file, converts it using markitdown, and returns the .md file + a short preview.
  Use --llm flag for image-heavy PDFs or scanned documents.
---

# doc2md — Document to Markdown Converter

Convert any document Ben sends into clean, LLM-ready markdown. No command needed — just detect the incoming file and run the pipeline.

## Trigger

**Activate this skill when:**
- An incoming Telegram message has a document/file attachment
- The file extension is: `.pdf`, `.docx`, `.doc`, `.xlsx`, `.xls`, `.pptx`, `.ppt`, `.html`, `.htm`, `.csv`, `.json`, `.xml`, `.epub`, `.jpg`, `.jpeg`, `.png`, `.gif`, `.webp`, `.wav`, `.mp3`
- No explicit user command required — file attachment = auto-convert

**Do NOT activate for:**
- Text messages without attachments
- Voice messages (those are transcription, not doc2md)
- Already-markdown files (`.md`)

## Conversion Pipeline

### Step 1 — Download the file

Use the `exec` tool to download the Telegram file to a temp directory:

```bash
# The file path will be available from the message attachment
# OpenClaw downloads Telegram files to a temp path automatically
# Use the path provided in the message context
```

The file will be available at a temp path in the message context. Use that path directly.

### Step 2 — Convert with markitdown

```bash
python3 /path/to/your/workspace/scripts/doc2md.py "<file_path>"
```

**For image-heavy PDFs or scanned documents** (lots of images, no selectable text):
```bash
python3 /path/to/your/workspace/scripts/doc2md.py "<file_path>" --llm
```

**Get a preview only:**
```bash
python3 /path/to/your/workspace/scripts/doc2md.py "<file_path>" --preview 500
```

### Step 3 — Save the output

```bash
OUTPUT_FILE="/tmp/$(basename '<file_path>' | sed 's/\.[^.]*$//').md"
python3 /path/to/your/workspace/scripts/doc2md.py "<file_path>" > "$OUTPUT_FILE"
```

### Step 4 — Send back to User

1. **Send the .md file** as a document attachment (use `message` tool with `filePath`)
2. **Send a short inline preview** — first ~500 chars as a text message:

```
✅ Converted: <original_filename>
📄 Format: <detected format>

---
<first 500 chars of markdown>
...
```

### Step 5 — Clean up

```bash
rm -f "<original_temp_file>" "$OUTPUT_FILE"
```

## Error Handling

| Situation | Response |
|-----------|----------|
| Unsupported format | "Sorry, I can't convert `.<ext>` files. Supported: PDF, Word, Excel, PowerPoint, HTML, images, and more." |
| Conversion produces empty output | "The conversion produced an empty result — the file may be encrypted, corrupted, or purely image-based. Try sending with a note to use `--llm` mode." |
| markitdown not installed | Run: `pip install markitdown --break-system-packages` |
| File too large (>50MB) | "That file is too large for conversion (>50MB). Try splitting it first." |
| Generic failure | "Conversion failed: `<error message>`. Let me know if you want to try a different approach." |

## LLM Mode — When to Use It

Use `--llm` flag automatically when:
- File is a `.pdf` AND the initial conversion returns mostly empty output or very short text
- User explicitly asks for better extraction ("it missed the tables", "the text looks garbled")

LLM mode uses the OpenClaw Codex subscription — it's not free but it's good for tricky documents.

## Example Interaction

```
User: [sends "Q1_Report.pdf"]

Agent: ✅ Converted: Q1_Report.pdf
     📄 Format: PDF (12 pages)

     ---
     # Q1 2026 Financial Report

     ## Executive Summary

     Revenue for Q1 2026 reached €4.2M, representing a 23% year-over-year
     increase compared to Q1 2025...

     [sends Q1_Report.md as file attachment]
```

## Notes

- The `.md` file is named after the original file (e.g. `report.pdf` → `report.md`)
- Always send BOTH the file attachment AND the inline preview
- Keep temp files in `/tmp/` and clean up after sending
- If User sends multiple files in quick succession, process them sequentially
