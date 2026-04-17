# openclaw-doc2md

An [OpenClaw](https://openclaw.ai) skill that converts documents to LLM-ready markdown — automatically triggered when you send any file attachment to your agent via Telegram.

Built by [Ben](https://github.com/benmillerat) as part of a multi-agent personal AI system.

---

## What it does

Drop any file into your Telegram chat with your OpenClaw agent. The skill:

1. Detects the incoming file attachment
2. Converts it to clean markdown using [markitdown](https://github.com/microsoft/markitdown) (Microsoft)
3. Sends the `.md` file back as an attachment
4. Shows a short inline preview in chat
5. Cleans up temp files

No command needed. Just send the file.

---

## Supported Formats

| Category | Formats |
|----------|---------|
| Documents | PDF, DOCX, DOC, PPTX, PPT, XLSX, XLS, EPUB |
| Data | CSV, JSON, XML |
| Web | HTML, HTM |
| Images | JPG, PNG, GIF, WebP (LLM mode) |
| Audio | WAV, MP3 (speech-to-text via LLM mode) |

Full format quality guide in [`references/supported-formats.md`](references/supported-formats.md).

---

## LLM Mode

For image-heavy PDFs, scanned documents, or image files, the skill can use an LLM (GPT-4o) to enhance extraction:

- **Auto-triggered** if standard conversion returns empty output
- **Manually triggered** by telling your agent "use LLM mode" or "it missed the tables"

Requires `openai` package and an active API key in your environment.

---

## Installation

### 1. Install markitdown

```bash
pip install markitdown
```

For LLM-enhanced mode (optional):

```bash
pip install markitdown openai
```

### 2. Copy skill files into your workspace

```
skills/
  doc2md/
    SKILL.md
    references/
      supported-formats.md
scripts/
  doc2md.py
```

### 3. Adjust paths in SKILL.md

Update the hardcoded paths in `SKILL.md` to match your workspace:

```bash
# Change this (example path — replace with your actual path):
python3 /path/to/your/workspace/scripts/doc2md.py

# To your path:
python3 /path/to/your/workspace/scripts/doc2md.py
```

---

## File Structure

```
.
├── SKILL.md                        # Agent instructions and skill config
├── doc2md.py                       # Conversion script (copy to scripts/)
└── references/
    └── supported-formats.md        # Full format support reference
```

---

## How it works

The skill uses [markitdown](https://github.com/microsoft/markitdown) — an MIT-licensed Microsoft library that converts 15+ document formats to markdown without requiring an API.

```
Telegram file → temp download → markitdown → .md file → back to chat
```

For LLM mode, markitdown uses OpenAI's GPT-4o Vision to interpret images, diagrams, and scanned pages.

---

## Dependencies

- Python 3.10+
- `markitdown` (Microsoft, MIT license)
- `openai` (optional, for LLM-enhanced conversion)
- OpenClaw (tested on 2026.4.14)

---

## Agent used in

This skill is used by both the **Steve** (main agent) and **Tim** (librarian agent) in my OpenClaw multi-agent setup. Tim handles incoming document conversions as part of his knowledge ingestion workflow.

---

## License

MIT
