# 🦞 openclaw-doc2md

An [OpenClaw](https://openclaw.ai) skill that converts Telegram attachments to Markdown using [MarkItDown](https://github.com/microsoft/markitdown). It returns the file and a short preview to the same chat.

Office documents, EPUB, HTML, CSV, JSON and XML convert automatically and locally. **PDFs require a trusted source and an explicit request.** The skill skips untrusted PDFs. The command-line tool assumes the caller has already made this trust decision.

```text
✅ Converted: report.pdf
📄 Format: PDF → Markdown

Preview:
<first meaningful excerpt>
```

See the [format guide](references/supported-formats.md) for limitations and the [skill instructions](SKILL.md) for the Telegram workflow.

## Installation

Use Python 3.10–3.14 on Linux or macOS. Copy `SKILL.md`, `doc2md.py`, `doc2md_worker.py`, **`doc2md_job.py`**, `requirements.txt` and `references/` into your workspace's `skills/doc2md/` directory. Run these commands there, including after an upgrade.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
```

Keep all three Python files together. OpenClaw uses the skill-local virtual environment. From a repository checkout, run `.venv/bin/python -m unittest -v` before changing parser versions. The PDF checks use internals of the versions pinned in `requirements.txt`.

## Local use

```bash
.venv/bin/python doc2md.py report.pdf --output report.md --preview 700
```

The output path must be new. Without `--output`, the script prints Markdown to standard output. With `--preview`, it prints a bounded excerpt and keeps the full content in the output file. The Python entry point is `doc2md.convert(path)`.

## Telegram file cleanup

Run Telegram jobs from the agent workspace. `--telegram-job` creates a private directory under `.openclaw/tmp` and returns a file path, a one-job receipt and a preview. Once OpenClaw's message tool finishes, the skill calls `doc2md_job.py --finish RECEIPT` from the same directory before replying. This removes the staged Markdown and its empty directory, including after a failed send. Regular `--output` files, source documents and OpenClaw's own media cache are outside this cleanup.

A separate Python process expires an unfinished handoff after five minutes. Send promptly. The fallback needs a host that allows the process to outlive the conversion command. A host shutdown or forced process termination can interrupt it.

## Limits

| Scope | Default |
| --- | --- |
| Input / UTF-8 output | 50 MiB / 32 MiB |
| Wall time | 30 seconds per file, including startup and retries |
| Linux worker | 1 GiB hard address-space limit or the existing lower limit |
| macOS worker | Stop above 1 GiB resident memory, sampled every 50 ms |
| PDF filter parameters | 65,536 columns, 32 colors, 16 bits per component |
| PDF cross-reference stream | 100,000 object slots and 100,000 total entries per stream |

A cross-reference index tells the reader where PDF objects are stored. The worker refuses to scan the entire index to recover a missing or empty page tree. Some large or damaged files that used to convert may now be rejected.

These limits apply per conversion. The macOS monitor can miss brief peaks. Process limits do not isolate the filesystem or network, or cap all jobs together. Keep the bot restricted to trusted senders, enforce access in OpenClaw and process one file at a time. The skill instructions alone cannot enforce sender identity.

## External services

Local mode (`--no-llm`) is the default. No API key is needed. Use the following options only with permission to send that file's content.

- `--llm` sends images or PowerPoint images to the configured OpenAI-compatible provider. Set `OPENAI_API_KEY` and optionally `--llm-model` (default `gpt-4o`). Charges may apply.
- `--auto-llm` first tries local conversion, then requests descriptions for images or PowerPoint results under 200 characters. Neither option adds text recognition to scanned PDFs.
- `--transcribe` sends WAV/MP3 audio to Google speech recognition. This requires optional dependencies, installed with `.venv/bin/python -m pip install 'markitdown[audio-transcription]==0.1.10'`. MP3 decoding also requires FFmpeg. Use a Python version compatible with the optional audio packages.

## License

MIT
