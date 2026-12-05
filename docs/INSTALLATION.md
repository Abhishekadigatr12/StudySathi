# Installation

## Development environment

Install Python 3.11+ and uv. From the repository root, synchronize dependencies and validate the local setup:

```powershell
uv sync --all-groups
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

The default environment omits PDF rendering. The optional extra resolved to WeasyPrint 70.0 (BSD-3-Clause). To install its Python package, run `uv sync --all-groups --extra pdf`. On Windows, install Pango and its dependencies in the MSYS2 UCRT64 shell with `pacman -S mingw-w64-ucrt-x86_64-pango`. In PowerShell, set `$env:WEASYPRINT_DLL_DIRECTORIES='C:\msys64\ucrt64\bin'` and prepend it to `$env:PATH` for the running process; this avoids a conflicting older Pango DLL being found first. See the [WeasyPrint Windows instructions](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html#windows) and [MSYS2 installer guide](https://www.msys2.org/docs/installer/). The `pdf` extra remains optional; Markdown output works without it.

## Local provider credentials

Copy `.env.example` to `.env` and set chosen provider keys locally. Copy `studynotes.example.toml` to ignored `studynotes.local.toml`, set exact model IDs and verified capabilities, and enable accounts. `.env` and local provider config are ignored by Git. Pass `env_file=".env"` explicitly to `load_provider_config` when using dotenv; config loading never searches for `.env` automatically. Provider API usage can incur charges separate from any ChatGPT subscription. Tests use synthetic mocked requests and never make paid calls.

The default runtime uses HTTPX for isolated REST adapters. No provider SDKs are required. Other providers expose different catalog metadata, so manual capability overrides may be needed.

## Local CLI

Copy `.env.example` to `.env` and `studynotes.example.toml` to `studynotes.local.toml`. Fill in variables for chosen accounts, set exact model IDs, and enable accounts. The CLI loads `.env` explicitly from the repository root by default; pass `--env-file` to select another file. `check` makes no network or generation calls. `models` performs model-catalog GET requests unless `--configured-only` is selected. `run` can incur provider charges. Credentials are not printed or stored in run manifests.

Supported recursive input formats are ChatGPT export JSON, PDF, DOCX, PPTX, Markdown, TXT/TEXT, and BMP/GIF/JPEG/PNG/TIFF/WebP images. Audio and other formats are reported unsupported. PDFs without extractable text are reported; PDF embedded image extraction, OCR, and transcription are not implemented. Original files are never modified. Duplicate input contents are skipped by SHA-256.

Markdown is always generated. PDF is opt-in and requires both `uv sync --extra pdf` and verified Windows native Pango dependencies. See [WeasyPrint Windows instructions](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html#windows). Native packages are not installed by this project; PDF can be omitted if dependencies are unavailable.

## Ingestion and notes

Use `StudyAnalyzer(router).analyze(report, run_id)` and `StudyNotePipeline(router).generate(analysis, run_id)` for lower-level Local Mode composition. Direct images and embedded DOCX/PPTX images are exposed by reference and routed only to vision-capable models; images are limited to 20 MiB each by default.
