# Phase 6 Study Notes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Generate verified, traceable study notes from Phase 5 analysis and export Markdown plus optional PDF.

**Architecture:** Add note/evidence contracts, a checkpointed Local Mode pipeline, deterministic plus model-assisted verification, safe Markdown/output services, and an isolated optional WeasyPrint exporter.

**Tech Stack:** Python 3.11+, dataclasses/JSON, existing Phase 4 router/workflow/usage/checkpoints, existing `markdown-it-py`, `pypdf`, and optional WeasyPrint.

**Spec:** `docs/superpowers/specs/2026-12-05-phase-6-notes-design.md`

## Global Constraints

- Consume `AnalysisResult`; never rerun Phase 3 ingestion or Phase 5 analysis.
- Keep model output source-grounded; resolve model evidence IDs only against the local evidence catalog.
- Correction attempts are bounded; unresolved issues remain visible.
- Markdown is canonical. WeasyPrint remains optional and outside default dependencies.
- Keep generated notes, PDFs, and sidecars under ignored `output/`; never overwrite inputs or existing successful outputs.
- Use synthetic fixtures/mock providers only. Do not read credentials or make provider calls.
- Do not implement CLI, MCP, OCR, image extraction, audio transcription, or Phase 7.

## Review Focus

- Invalid evidence ID or fabricated citation: reject or mark unsupported; never render it as a source citation.
- Missing topics, definitions, or contradictions: report coverage gaps and preserve disagreements.
- Inferred/unsupported claim: visibly label it and retain explanation.
- Interrupted/corrected generation: reuse completed stages and keep correction count bounded.
- Duplicate/unsafe filename or PDF failure: preserve existing files and Markdown, return a clear export issue.

---

### Task 1: Evidence and note contracts

**Files:** Create `src/studynotes/notes/models.py`, `evidence.py`, `__init__.py`; test `tests/unit/test_note_models.py`, `tests/unit/test_note_evidence.py`.

**Interfaces:** `EvidenceCatalog.from_analysis(analysis)`, `StudyNote.from_json(text, catalog)`, `NoteOutline.from_json(text, catalog)`.

- [ ] Write tests for evidence ID creation, strict structured-note validation, claim status, and locator resolution.
- [ ] Run tests and confirm expected missing-interface failures.
- [ ] Implement minimal immutable contracts/catalog and validation.
- [ ] Run focused tests.

### Task 2: Planning, drafting, verification, and checkpoints

**Files:** Create `src/studynotes/notes/verification.py`, `pipeline.py`; test `tests/unit/test_note_verification.py`, `tests/unit/test_note_pipeline.py`.

**Interfaces:** `StudyNotePipeline(router, checkpoints=None, max_output_tokens=3000, max_corrections=1).generate(analysis, run_id, detail_level) -> NoteGeneration`.

- [ ] Test outline/plan, three detail levels, citations/evidence, topic/definition/contradiction coverage, semantic verification issues, bounded correction, failover, and checkpoint reuse.
- [ ] Run tests red, then implement structured plan/draft/verify/correction stages via `WorkflowRunner`.
- [ ] Resolve source references from evidence IDs locally; never trust model-supplied paths/locators.
- [ ] Preserve unresolved verification report issues and provider metadata.
- [ ] Run focused tests.

### Task 3: Markdown and safe output management

**Files:** Create `src/studynotes/notes/markdown.py`, `output.py`; test `tests/unit/test_note_markdown.py`, `tests/unit/test_note_output.py`.

- [ ] Test schema-aligned headings, omitted empty sections, citations, inferred labels, tables, formulas/code, Unicode, safe unique names, atomic writes, metadata, and source preservation.
- [ ] Run tests red, implement Markdown renderer and output manager under `output/markdown/`.
- [ ] Keep generated content UTF-8 and preserve existing output files on collisions/failures.
- [ ] Run focused tests.

### Task 4: Optional PDF exporter

**Files:** Create `src/studynotes/notes/pdf.py`, `templates/study-notes.css`; test `tests/integration/test_note_pdf.py`.

- [ ] Test graceful missing-extra error and, when WeasyPrint/Pango is installed, real PDF pages/text/Unicode/tables and no blank trailing page.
- [ ] Render only Markdown-derived HTML with raw HTML disabled and network fetching blocked.
- [ ] Use page-number CSS, stable margins/type styles, repeating table headers, and temporary-file replacement.
- [ ] Verify Markdown remains available if PDF rendering fails.
- [ ] Run PDF tests with the approved Windows native setup.

### Task 5: Documentation and full verification

**Files:** Update `README.md`, `docs/ARCHITECTURE.md`, `docs/WORKFLOWS.md`, `docs/INSTALLATION.md`, `docs/ROADMAP.md`, `docs/DECISIONS.md`.

- [ ] Move the existing ChatGPT workflow and release verification roadmap entries to Phases 7 and 8 to resolve the current roadmap conflict.
- [ ] Document API, output folders, citations, detail levels, verification limitations, optional PDF setup, and remaining unsupported media.
- [ ] Resolve `uv.lock` for the already-declared optional PDF extra and verify it.
- [ ] Run `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, and `uv lock --check`.
