# Installation

## Development environment

Install Python 3.11+ and uv. From the repository root:

```powershell
uv sync --all-groups
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

The default environment omits PDF rendering. Use `uv sync --all-groups --extra pdf` only after the WeasyPrint version and its native system dependencies have been verified for the target Windows setup. The `pdf` group is deliberately optional; the package may require native libraries in addition to Python dependencies.

## Local provider credentials

Copy `.env.example` to `.env` and set chosen provider keys locally. Copy `studynotes.example.toml` to ignored `studynotes.local.toml`, set exact model IDs and verified capabilities, and enable accounts. `.env` and local provider config are ignored by Git. Pass `env_file=".env"` explicitly to `load_provider_config` when using dotenv; config loading never searches for `.env` automatically. Provider API usage can incur charges separate from any ChatGPT subscription. Tests use synthetic mocked requests and never make paid calls.

The default runtime uses HTTPX for isolated REST adapters. No provider SDKs are required. FreeModel is the first-priority example gateway; its account has one key and model access is discovered from its authenticated model catalog. Other providers expose different catalog metadata, so manual capability overrides may be needed.

## Ingestion foundation

Phase 3 exposes ingestion through Python; there is no CLI yet:

```python
from studynotes.ingestion import IngestionService

report = IngestionService("input").ingest_directory()
for document in report.documents:
    print(document.title, document.kind, len(document.segments))
for issue in report.issues:
    print(issue.code, issue.source_path, issue.message)
```

Supported inputs are ChatGPT conversation JSON, PDF, DOCX, PPTX, Markdown, text, and common image formats. Use `StudyAnalyzer(router).analyze(report, run_id)` for Local Mode source analysis. Scanned PDFs are reported when text is unavailable; PDF-embedded image extraction and OCR are not implemented. Direct images and embedded DOCX/PPTX images are exposed by reference and sent as bytes only to vision-capable models; images are limited to 20 MiB each by default. Audio transcription is not implemented. Provider routing, structured source-analysis stages, generic checkpoints, and usage/failover reporting are available. Final note writing, PDF export, CLI, and MCP are not implemented.
