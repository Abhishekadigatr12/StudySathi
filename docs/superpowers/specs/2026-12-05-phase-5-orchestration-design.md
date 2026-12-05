# Phase 5 Multimodal Analysis Design

## Intent

Connect Phase 3 `IngestionReport` records to Phase 4 provider routing. Local VS Code Mode should create source-grounded intermediate analysis that can be resumed after interruption, while reporting content it could not analyze. This phase stops before final study-note writing and PDF rendering.

## Goals and boundaries

- Analyze ChatGPT exports, PDF, DOCX, PPTX, Markdown, text, and supported images from existing ingestion records.
- Preserve source IDs and locators in structured outputs; reject malformed model output and references to unknown sources.
- Process bounded text chunks and pass actual accessible images only to routes requiring `image_input`.
- Compose five logical roles as reusable, checkpointed stages; reuse the configured provider/model and Phase 4 reports/failover.
- Mark unsupported or unprocessed material explicitly. Audio is supported only as already-transcribed text; no audio API or OCR is added.
- Do not implement final notes, templates, PDF export, CLI, MCP, or new provider SDKs.

## Approaches considered

1. One large request: minimal call count, but weak recovery and coarse source attribution.
2. Five independent role calls: clear boundaries, but can repeat context and cost.
3. Checkpointed logical stages with bounded source chunks: keeps roles and resume points while avoiding separate agents/models and unnecessary repeated source payloads. Selected because it fits the current generic `WorkflowRunner` and routing contracts.

## Design

Add provider-neutral dataclasses and a strict JSON decoder/validator for source references, topic maps, explanations, definitions, examples, synthesis, uncertainty, and unsupported content. Source references pair an ingestion source ID with a known segment/message/image locator. Build bounded chunks from `TextSegment` and conversation messages; image references are read only when accessible and become `ImagePart` input with required vision capability. Report unreadable images without claiming visual analysis.

An `StudyAnalyzer` builds the five Phase 5 role stages and executes them with `WorkflowRunner`; structured provider responses are parsed and validated before being returned as analysis. Stage fingerprints include source content, image digests, schema version, prompt version, and route context through the existing checkpoint path. Usage and failover remain owned by Phase 4.

## Validation and risks

Tests use synthetic `DocumentRecord` values and mock routers. Provider output is untrusted: malformed JSON, missing required fields, or fabricated source references fail safely. Checkpoints hold generated analysis and remain under ignored `output/`. Context sizing uses a conservative character estimate, not provider tokenization. Direct/embedded image support is limited to bytes already exposed by ingestion; PDF image extraction, OCR, and audio transcription remain unimplemented.

## Documentation

Update architecture, provider, workflow, and roadmap documents to distinguish source analysis from later final note generation. No dependency or approved architecture decision changes are expected.
