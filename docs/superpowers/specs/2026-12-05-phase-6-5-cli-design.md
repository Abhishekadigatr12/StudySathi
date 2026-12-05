# Phase 6.5 Local CLI Design

## Goal and scope

Expose the existing ingestion, routing, analysis, and note-generation services through a local command-line application. Add no provider integrations, CLI framework dependency, or business logic duplication. Do not read credentials in tests or make real provider calls during development.

## Architecture

- `studynotes.application` owns input discovery, streaming SHA-256 duplicate detection, bounded file batches, secret-free run manifests, resume validation, token/cost guards, report assembly, and composition of existing services.
- `studynotes.cli` is a standard-library `argparse` adapter for `check`, `run`, `resume`, and `models`.
- The installed `studysathi` command is declared as a project console script. `check` validates local files/config and credentials without network access. `models` discovers catalogs with GET-only provider calls and never issues generation requests.
- Runs use a stable run ID through the existing router, analyzer, note pipeline, checkpoints, and usage tracker. Batch namespaces distinguish Phase 5 cross-source checkpoints while preserving the main run ID for usage reporting.
- Run manifests store options, relative input paths and content hashes, safe routing fingerprints, statuses, and output paths. They never store environment values, provider keys, prompts, or source text.
- Supported files are scanned recursively, deduplicated by content hash, and ingested a bounded batch at a time. Unsupported extensions and ingestion failures are reported. Original inputs are read-only.
- Token limits reserve each stage's estimated input plus configured maximum output before provider calls. Cost caps require known configured per-model rates and reserve the maximum enabled-account estimate; unknown rates fail closed. Tracker reports remain estimates and preserve unknown costs.

## User controls

`run` supports input/output/config/env paths, detail depth, optional PDF, maximum token/cost budgets, and bounded batch size. `resume [run-id]` defaults to the newest incomplete run and rejects changed inputs or routing configuration. `models --configured-only` avoids catalog discovery; default `models` fetches model catalogs without generation.

## Non-goals

No web service, database, MCP, new providers, OCR, audio transcription, or Phase 7 work. No installation or change of system-wide software/settings.

## Known boundaries

One source file is parsed at a time inside each bounded batch; individual unusually large files can still require substantial parser memory. Cross-source synthesis runs within each batch; final note synthesis still receives all merged analysis records. Phase 6 does not automatically split an oversized final note across model contexts.
