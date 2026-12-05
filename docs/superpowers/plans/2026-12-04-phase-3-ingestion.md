# Phase 3 Ingestion Implementation Plan

**Goal:** Ingest the supported user-provided conversation, document, and image inputs into traceable normalized records with file-level reports.

**Architecture:** Keep immutable source metadata and extracted segments in shared ingestion models; dispatch parsers through an ingestion service; keep ChatGPT graph parsing separate from document-format adapters. Preserve image inputs as references for later multimodal consumers. Do not add providers, orchestration, CLI, or MCP.

### Task 1: Shared ingestion records and ChatGPT JSON parser

**Files:** `src/studynotes/ingestion/models.py`, `src/studynotes/ingestion/parsers/chatgpt.py`; unit tests under `tests/unit/`.

Test before implementation: export ordering, branch/current-node metadata, message metadata, malformed JSON and content parts. Keep all messages and deterministic ordering.

### Task 2: PDF, DOCX, PPTX, and image adapters

**Files:** `src/studynotes/ingestion/parsers/documents.py`; unit tests under `tests/unit/`.

Preserve page, paragraph/table, slide/shape, and image source locations. Use existing dependencies; images return a multimodal reference without image interpretation.

### Task 3: Ingestion service and reports

**Files:** `src/studynotes/ingestion/service.py`, parser package exports; integration tests under `tests/integration/`.

Scan explicit roots deterministically, classify unsupported or unreadable inputs, continue after file-level failures, and never modify or copy source files.

### Task 4: Documentation and verification

Update workflow, installation, architecture, and roadmap status. Run Ruff, formatting, and the complete offline pytest suite. Report limitations, dependency changes, and results. Phase 4 remains gated on user approval.
