# Supported attachments

| Formats | Conversion | Limits |
| --- | --- | --- |
| PDF | Extract selectable text and tables locally | Only on explicit request from a trusted source. Scans need separate text recognition. |
| DOCX, PPTX | Word content and slides | Export old DOC and PPT files to DOCX and PPTX first. Optional image descriptions for PPTX use `--llm`. |
| XLSX, XLS | Convert sheets to Markdown tables | Very large sheets may exceed the conversion limits. |
| CSV | Markdown table | Use a comma as the separator. |
| HTML, HTM, EPUB | Convert document content to Markdown | Local files only. |
| JSON, XML | Keep the text | No schema validation or automatic restructuring. |
| JPG, JPEG, PNG, GIF, WebP | Request an image description with `--llm` | Requires consent and a provider that accepts the image type. |
| WAV, MP3 | Transcribe with `--transcribe` | Requires consent for Google speech recognition and the optional audio packages. |

The skill skips URLs, voice messages, archives, video, encrypted files and unsupported extensions. For the precise limits and installation steps see the [README](../README.md).
