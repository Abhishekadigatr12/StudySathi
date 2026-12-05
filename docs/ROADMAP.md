# Development roadmap

The repository remains one GitHub project. Phases 2 through 6.5 are implemented. Multi-provider routing, multimodal source analysis, Local Mode note generation, source-grounded verification, Markdown export, and the local CLI are available.

| Phase | Scope | Status |
|---|---|---|
| 1. Research and architecture | Research, architecture, dependency and licensing decisions | Complete before repository foundation. |
| 2. Repository foundation | Project config, docs, instructions, skills, input/output layout | Complete. |
| 3. Local ingestion | ChatGPT export parsing, document extraction, validation, error reports | Complete. |
| 4. Local AI provider infrastructure | BYOK config, provider abstraction, routing, checkpoints, usage | Complete. |
| 5. Multimodal source analysis | Source understanding, topics, explanations, cross-source synthesis, traceability | Complete. |
| 6. Local study note generation | Evidence-grounded notes, bounded verification/correction, Markdown, optional PDF | Complete; WeasyPrint is optional. |
| 6.5. Local CLI | Configuration checks, recursive input processing, run/resume, reports and exports | Complete; native PDF prerequisites remain optional. |
| 7. ChatGPT-assisted workflow | Refine repository-guided workflow using active ChatGPT session | Planned; remains independent from Local Mode credentials. |
| 8. Release verification | Full suite, installation, documentation, release readiness | Planned; live provider checks remain opt-in. |

## Phase 4 implementation record

Provider-neutral request/response and error contracts, account configuration, provider and model registries, capability-aware routing, bounded retries, account/provider failover, sanitized usage reports, and generic stage checkpoints are implemented. Adapters cover FreeModel, OpenAI, Anthropic, Gemini, Groq, and OpenRouter where compatible. Automated tests use fake adapters and make no paid calls.

## Phase 5 implementation record

Analysis records validate source IDs and locators for summaries, claims, topics, terminology, examples, explanations, comparisons, contradictions, uncertainty, unsupported content, and ingestion issues. Bounded structured stages reuse Phase 4 routing and checkpoints. Accessible images route only to vision-capable models. PDF embedded image extraction, OCR, and audio transcription remain unsupported.

## Phase 6 implementation record

`StudyNotePipeline` consumes Phase 5 `AnalysisResult`, uses structured outline/draft/review stages, estimates input tokens for context-aware routing, resolves only local evidence IDs, verifies topic/subtopic/definition and contradiction citation coverage, and allows at most one correction followed by a final review. Markdown supports evidence-backed tables and is canonical under ignored `output/markdown/`, with a generation metadata sidecar. Optional WeasyPrint creates PDFs under ignored `output/pdf/`; raw HTML and resource loading are disabled. Local Windows PDF validation used WeasyPrint 70.0 with MSYS2 UCRT64 Pango. Automatic multi-request chunking of an analysis too large for every configured context is not implemented. ChatGPT-assisted workflow refinement and release verification are not part of Phase 6.
