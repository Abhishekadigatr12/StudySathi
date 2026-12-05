# Development roadmap

The repository remains one GitHub project. Phases 2 through 5 are complete. Multi-provider routing and source-grounded intermediate analysis are implemented for Local VS Code Mode. Final note generation and PDF export remain future work.

| Phase | Scope | Multi-provider relationship |
|---|---|---|
| 1. Research and architecture | Research, architecture, dependency and licensing decisions | Complete before repository foundation. |
| 2. Repository foundation | Project config, docs, instructions, skills, input/output layout | Complete. |
| 3. Local ingestion | Input scanning, ChatGPT export parsing, document extraction, validation, error reports | Complete: provider-neutral ingestion records, parsers, image references, and synthetic unit/integration coverage. |
| 4. Local AI provider infrastructure | BYOK config, provider abstraction, routing, checkpoints, usage | Complete: six provider adapters, named accounts, dynamic/manual capabilities, bounded retry/failover, sanitized usage, and resumable generic stages. |
| 5. Multimodal source analysis | Source understanding, topics, explanations, cross-source synthesis, traceability | Complete: bounded structured stages reuse Phase 4 routing, failover, usage reports, and checkpoints. Final note generation is not included. |
| 6. ChatGPT workflow | Refine and validate repository-guided workflow | Keep independent from Local Mode credentials and provider router. |
| 7. Release verification | Full test suite, docs, installation and release readiness | Include offline failover and interrupted-run tests; live provider checks must be opt-in and never required for the basic suite. |

## Phase 4 implementation record

1. Define normalized provider request/response and error contracts; tested with fake adapters.
2. Add account configuration, secret references, provider registry, and model capability metadata.
3. Add compatible-route selection for required input/output capabilities, account priority, enable/disable, and local budget.
4. Add failure classification, retry limits, `Retry-After`, jitter, cooldown, and deterministic retry tests.
5. Add stage checkpoint/resume and usage/failover reports for Phase 5 analysis stages.
6. Add provider adapters for FreeModel, OpenAI, Anthropic, Gemini, Groq, and OpenRouter where their API contracts are verified; keep model IDs, limits, error mapping, and prices provider-specific.
7. Run the complete offline suite and report any unsupported provider/model capability clearly. No paid API tests are required.

Phase 4 acceptance includes all cases in `PROVIDER_ROUTING.md`, including quota exhaustion, transient rate limits, invalid credentials/requests, provider outage, capability mismatch, account priority/budgets, cost-unknown reporting, secret redaction, and interrupted workflow resumption. Do not mark the phase complete until these tests pass.

## Phase 5 implementation record

1. Validate source summaries, claims, topics, terminology, examples, explanations, comparisons, contradictions, uncertainty, and unsupported-content records against known source references.
2. Preserve source IDs, page/slide/message/segment locators, and character ranges for text chunks.
3. Process source chunks within configured character bounds and reduce cross-source synthesis in bounded batches.
4. Pass accessible image bytes only on requests requiring vision capability; report inaccessible or over-limit images.
5. Validate structured responses before checkpointing and resume completed stages through `WorkflowRunner`.
6. Use only synthetic test records and mocked providers; no new runtime dependencies or paid calls.

PDF embedded image extraction, OCR, and audio transcription remain unsupported. Final study-note generation, templates, and PDF export remain outside Phase 5.
