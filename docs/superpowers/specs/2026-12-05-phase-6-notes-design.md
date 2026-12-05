# Phase 6 Study Notes Design

## Intent and boundary

Turn a validated Phase 5 `AnalysisResult` into source-grounded notes, a verification report, canonical Markdown, and optionally a PDF. The Local Mode pipeline consumes analysis results directly and never reruns ingestion or Phase 5 analysis. The ChatGPT-assisted workflow remains independent from Local Mode credentials.

## Design choices

1. Do not generate Markdown directly in one model response: it is harder to validate citations, coverage, and structured content.
2. Do not hand-build PDF byte streams: page layout, Unicode, tables, and typography would be unreliable.
3. Use structured plan/draft/verification stages through Phase 4 routing, then deterministic validation and a bounded correction pass. Render canonical Markdown from the validated note model; optionally render its HTML with existing WeasyPrint extra.

## Contracts and behavior

- Build a local evidence catalog from Phase 5 records; the model references stable evidence IDs. The application resolves IDs to known source locators, so model text cannot invent a citation location.
- Include detail level (`concise`, `standard`, `detailed`) as prompt input. It controls length/depth only.
- Validate model JSON strictly. A note claim is `supported`, `inferred`, or `unsupported`; unreferenced claims cannot be presented as supported.
- Deterministically verify evidence IDs, source citations, topic/definition/contradiction coverage, and explicit uncertainty. A structured model review can add semantic issues, but its approval is not proof.
- Permit at most one configurable correction attempt and preserve unresolved issues in the final note/report.
- Render UTF-8 Markdown with source citations and only non-empty sections from the supplied output schema. Render PDF from Markdown-derived HTML, with fixed CSS, page numbers, repeatable table headers, and no network resource fetching.
- Write outputs only under ignored output folders, with safe unique names, atomic writes, and a metadata sidecar. Never overwrite source inputs or successful earlier outputs. Preserve Markdown if PDF rendering fails.
- Reuse Phase 4 `WorkflowRunner`, checkpoints, router, and usage tracker. No new AI provider or required dependency.

## PDF dependency

Reuse the already-declared optional `weasyprint>=62` extra. Keep it out of default dependencies. The current Windows environment lacks WeasyPrint and Pango; actual PDF integration tests require the user-approved optional Python extra plus the documented MSYS2 UCRT64 Pango runtime and DLL path. If that setup cannot be completed, retain the working Markdown path and report PDF runtime setup as blocked rather than claiming PDF validation.

## Non-goals

No CLI, MCP, web service, OCR, embedded PDF image extraction, audio transcription, new provider, or Phase 7 work.
