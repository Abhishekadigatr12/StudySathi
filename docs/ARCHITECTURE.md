# Architecture

## Scope

StudyNotes AI is a local, repository-first project. It has two intended usage modes: a local workflow using the user's own provider credentials, and a ChatGPT-assisted workflow using repository instructions and user-supplied materials. No website, hosted backend, database, or MCP server is part of this stage.

## Boundaries

- `src/studynotes/` contains reusable ingestion and Local AI provider services, contracts, and adapters.
- Provider and command-line adapters must call the same application services; neither owns business rules.
- Parsing and rendering components should have explicit input/output contracts and report errors instead of silently skipping files.
- Markdown is the canonical note output. PDF rendering consumes that Markdown-derived content.
- The future MCP adapter, if approved in a later phase, will call the same application services rather than duplicate logic.

## Ingestion foundation (Phase 3)

`IngestionService` scans an explicitly supplied input root or ingests explicit paths. Format parsers return shared `DocumentRecord` values with source path, media type, size, modification time, content hash, metadata, and location-aware text segments. ChatGPT messages retain export IDs, roles, timestamps, parent/child relationships, active-branch markers, deterministic ordering, and unrecognized content-part metadata. PDF pages, DOCX paragraphs/tables, and PPTX slides/shapes keep locators.

Source files are read in place and never copied, rewritten, or deleted. The service returns an `IngestionReport` with per-file and per-page issues; `to_dict()` provides a serializable report. Unsupported, malformed, unreadable, encrypted, or image-only inputs are reported instead of silently dropped. Direct images and embedded DOCX/PPTX images become `ImageReference` objects carrying the original container path, media type, size, hash, package location where relevant, and a `read_bytes()` interface for later multimodal consumers. Phase 3 does not interpret image contents or run OCR.

## Local AI provider routing

Local Mode uses a provider-neutral contract. Provider-specific REST adapters normalize requests, responses, usage metadata, streaming, and errors; a provider registry supplies configured account adapters; a separate model capability registry describes each provider/model pair. A routing service selects only enabled, eligible account/model pairs that satisfy the stage's required input and output capabilities. FreeModel, OpenAI, Gemini, Anthropic, Groq, and OpenRouter are supported behind isolated adapters. HTTPX is the only provider transport dependency; no vendor SDKs are required.

Configuration supports multiple named accounts per provider, user-defined account priority, model selection, enable/disable, and optional local monthly spending limits. Secrets are referenced by environment-variable name, never embedded in checked-in configuration. Catalog discovery is dynamic when available; manual per-model overrides fill missing capabilities. Unknown required capability metadata fails closed.

The router classifies rate limits, billing/quota exhaustion, authentication/permission failures, invalid requests, and service/network outages separately. Temporary rate limits use `Retry-After` or `retry-after-ms` when valid and bounded exponential backoff with jitter otherwise; retry count and total delay are capped. Provider-wide quota/rate-limit failures do not rotate to another account at the same provider. Authentication failures may try another explicitly configured account. Invalid requests fail promptly rather than entering a retry loop. Invalid credentials are not retried on the same account. Provider outages receive a short in-memory cooldown.

Completed generic stage results are checkpointed locally with a request fingerprint and stage metadata. A provider switch resumes at the failed stage and preserves earlier successful outputs. Per-run reports record provider/model, token usage, known cost estimates, normalized errors, retry/fallback events, and model changes. Unknown cost stays unknown; no pricing is invented. Ambiguous timeouts and partial stream failures are not automatically resubmitted. ChatGPT-assisted Mode remains separate and does not load this project's API keys.

## Multimodal source analysis (Phase 5)

`StudyAnalyzer` consumes an `IngestionReport` and returns validated intermediate analysis: source metadata and summaries, grounded claims, topics, terminology, examples, explanations, cross-source comparisons, contradictions, uncertainty, unsupported content, and ingestion issues. Logical roles run as bounded structured stages through `WorkflowRunner`; source analysis and content understanding share an initial request per source chunk, and cross-source synthesis uses bounded reduction batches. Outputs retain source IDs plus segment, message, page, slide, and character-range locators where available. Fresh outputs are validated before checkpointing. `StudyNotePipeline` consumes the `AnalysisResult` directly, creates a local evidence catalog, requests outline/draft/review stages through the Phase 4 runner, then applies deterministic evidence and coverage checks. At most one correction pass is allowed. Model-generated evidence IDs are resolved locally; model-supplied source paths are never rendered. Semantic model review is advisory and unresolved issues remain visible. Markdown is canonical, and optional PDF export renders Markdown-derived HTML with raw HTML and resource loading disabled.

Accessible direct and DOCX/PPTX embedded images are read as actual bytes and routed only when the model supports `image_input`. The default image size cap is 20 MiB per image. PDF embedded-image extraction, OCR, and audio transcription are not implemented. Transcript text can be analyzed as text; audio bytes cannot. Image source content is not considered analyzed if it cannot be read or routed to a vision-capable model.

## User-data flow

Materials are supplied explicitly under `input/`. Generated Markdown, PDFs, and reports belong under `output/`. Both trees are local, ignored by Git, and represented by tracked `.gitkeep` files only. No automatic account access, upload, telemetry, or remote storage is planned.

## Local CLI and application runner (Phase 6.5)

`studynotes.cli` is a standard-library `argparse` adapter. `studynotes.application` composes existing ingestion, routing, Phase 5 analysis, Phase 6 note generation and verification, Markdown output, and optional PDF export. Recursive discovery hashes files in 1 MiB blocks, deduplicates by SHA-256, and processes bounded batches. Run manifests contain relative input paths, hashes, options, status, routing fingerprint, and output references; they contain no keys, prompts, or source text. Resume validates the source snapshot and routing fingerprint, then matching Phase 4 checkpoints skip completed stages. Phase 5 stage namespaces avoid cross-batch checkpoint collisions. Token/cost budgets are conservative local estimates; cost caps require prices for all enabled configured models. See `WORKFLOWS.md` for exact commands and limitations.

## Phasing

Phases 2 through 6.5 repository setup, ingestion, Local AI provider infrastructure, multimodal analysis, note generation, and the local CLI are implemented. ChatGPT-assisted workflow refinement and release verification remain future work. See `docs/ROADMAP.md` and `docs/DECISIONS.md`.
