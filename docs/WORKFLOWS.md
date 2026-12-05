# Workflows

## Local workflow

The user may place materials in the documented input folders and call `IngestionService("input").ingest_directory()` from Python. Pass the returned `IngestionReport` to `StudyAnalyzer(router).analyze(report, run_id)` to receive validated, source-grounded intermediate analysis. Original files remain untouched. Phase 4 routing, failover, checkpoints, and usage reports are reused. Checkpoints and usage logs remain in the ignored `output/reports/` tree. Final study-note writing and output export remain future work. See `AI_PROVIDERS.md` and `PROVIDER_ROUTING.md`.

## ChatGPT-assisted workflow (planned)

The user will provide ChatGPT with relevant repository instructions and source files, then request structured notes that follow the repository schemas and verification guidance. This mode uses the active ChatGPT session and does not read or use Local Mode API keys. Connecting a repository does not imply arbitrary code execution or automatic access to past conversations. PDF creation depends on the current ChatGPT environment; Markdown remains the fallback source.

The ingestion API, Local Mode provider infrastructure, and Local Mode source analysis are implemented. ChatGPT-assisted analysis continues to use the active ChatGPT session without Local Mode credentials. Final note generation and PDF export remain future work.
