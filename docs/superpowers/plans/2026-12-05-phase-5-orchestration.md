# Phase 5 Multimodal Orchestration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn ingested source records into validated, source-grounded intermediate analysis using Phase 4 routing and checkpoints.

**Architecture:** Add small schemas/chunking modules and an orchestration service. Reuse `Router`, `WorkflowRunner`, `ImagePart`, and ingestion records; provider adapters remain unchanged.

**Tech Stack:** Python 3.11+, dataclasses, standard library JSON, existing HTTPX/provider stack, pytest.

**Spec:** `docs/superpowers/specs/2026-12-05-phase-5-orchestration-design.md`

## Global Constraints

- Do not implement final notes, PDF export, CLI, MCP, OCR, image extraction, or audio transcription.
- Never send image references as vision input without reading actual image bytes.
- Preserve source IDs and known source locators on claims and comparisons.
- Tests must use synthetic input and mocked providers; no credentials or paid calls.
- Keep Phase 4 provider and routing responsibilities unchanged.

## Review Focus

- Fabricated source reference: reject output unless source and locator are known.
- Oversized document: split within configured character bounds and preserve segment locators.
- Image-only material: route with actual bytes and `image_input`; report unreadable images.
- Malformed structured output: fail safely and do not accept it as an analysis result.
- Interrupted workflow: reuse completed checkpoints and avoid duplicate model calls.

---

### Task 1: Analysis schemas and chunking

**Files:** Create `src/studynotes/analysis/models.py`, `src/studynotes/analysis/chunking.py`, `src/studynotes/analysis/__init__.py`; test `tests/unit/test_analysis_models.py`, `tests/unit/test_analysis_chunking.py`.

**Interfaces:** `AnalysisResult.from_json(text, known_references) -> AnalysisResult`; `build_source_chunks(document, max_chars) -> tuple[SourceChunk, ...]`.

- [x] Test JSON validation, required fields, source/locator validation, and bounded chunks preserving source locators.
- [x] Run those tests and confirm failures are due to missing interfaces.
- [x] Implement only the validated models and chunk builder needed by those tests.
- [x] Run focused tests and confirm they pass.

### Task 2: Phase 5 orchestration

**Files:** Create `src/studynotes/analysis/orchestrator.py`; test `tests/unit/test_analysis_orchestrator.py` and `tests/integration/test_analysis_workflow.py`.

**Interfaces:** `StudyAnalyzer(router, checkpoints=None, max_chunk_chars=12000, max_output_tokens=3000, max_image_bytes=20971520).analyze(report, run_id) -> AnalysisResult`.

- [x] Test text-only stages, multiple sources, image bytes/vision requirement, unsupported image reporting, schema validation, attribution, and provider failure/resume using a fake router.
- [x] Run focused tests and confirm failures are due to missing behavior.
- [x] Implement analysis, understanding, topics, explanations, and cross-source comparison as staged structured requests through `WorkflowRunner`.
- [x] Ensure stage outputs validate before they are exposed; preserve per-stage source references and intermediate results.
- [x] Run focused tests and confirm they pass.

### Task 3: End-to-end, limits, and documentation

**Files:** Extend analysis tests for interruption, malformed output, large input, contradiction attribution, usage/no duplicate calls; update `docs/ARCHITECTURE.md`, `docs/AI_PROVIDERS.md`, `docs/WORKFLOWS.md`, `docs/ROADMAP.md`, and `docs/INSTALLATION.md`.

- [x] Add synthetic tests for checkpoint resume, chunking, no redundant calls, multiple source kinds, and report limitations.
- [x] Run targeted tests and confirm expected failures before implementation changes.
- [x] Complete integration and update docs to accurately describe Phase 5 and remaining audio/OCR/image extraction limitations.
- [x] Run `py -3.11 -m uv run ruff check .`, `py -3.11 -m uv run ruff format --check .`, `py -3.11 -m uv run pytest`, and `py -3.11 -m uv lock --check` using the normal uv cache.
