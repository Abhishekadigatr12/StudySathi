# Workflows

## Local workflow

### One-command CLI workflow

From the repository root in Windows PowerShell:

```powershell
uv sync --all-groups
Copy-Item .env.example .env
Copy-Item studynotes.example.toml studynotes.local.toml
# Edit .env and studynotes.local.toml with chosen credentials and model IDs.
uv run studysathi check
uv run studysathi run --detail standard
```

Place textbooks, learning resources, and ChatGPT JSON/TXT exports anywhere under `input/`. Files are scanned recursively, unsupported extensions are warned about, and duplicate content is skipped. Original files are never modified. Markdown is saved under `output/markdown/`; reports, checkpoints, usage, and secret-free run manifests are under `output/reports/`.

Windows PowerShell commands:

```powershell
uv run studysathi check --input-dir .\input --config .\studynotes.local.toml --env-file .\.env
uv run studysathi run --detail concise --input-dir .\input --output-dir .\output
uv run studysathi run --detail detailed --pdf --max-tokens 50000 --max-cost-usd 2.50
uv run studysathi resume
$runId = "paste-run-id-here"
uv run studysathi resume $runId
uv run studysathi models --configured-only
uv run studysathi models
```

`check` validates local configuration and credential presence without network calls. `models` without `--configured-only` makes catalog-only requests, not generation requests. The cost cap is a conservative estimate using configured prices and fails closed if any enabled model lacks price rates. Usage estimates are not billing statements. Resume verifies input hashes, options, and routing settings before reusing successful stage checkpoints. Cross-source synthesis is scoped to each input batch. A killed process leaves a resumable run manifest. PDF requires the optional extra and Windows native Pango; Markdown works without it. See [Installation](INSTALLATION.md) and [Configuration](CONFIGURATION.md).

The user supplies materials explicitly. Call `IngestionService("input").ingest_directory()`, then pass its report to `StudyAnalyzer(router).analyze(report, run_id)`. Pass the resulting `AnalysisResult` to `StudyNotePipeline(router).generate(analysis, run_id, detail_level="standard")`. Detail level accepts `concise`, `standard`, or `detailed`.

Render canonical Markdown with `render_markdown(result.note, result.catalog, result.verification)` and write it with `OutputManager().write_markdown(..., report=result.to_report())`. Markdown and metadata are written under ignored `output/markdown/`; the sidecar records verification and per-stage provider/model/token information. Phase 4 usage logs include estimates and failover events when available. Optional `PdfExporter().export(title, markdown)` writes under ignored `output/pdf/`; unavailable WeasyPrint/Pango is reported and does not remove Markdown. Checkpoints and usage logs stay under ignored `output/reports/`. Original input files are never modified.

Verification reports deterministic evidence and coverage checks plus advisory model review. The pipeline permits at most one correction; remaining gaps appear in the report. Requests estimate input tokens so the router can reject models without enough declared context. Analysis larger than every configured model's context fails clearly; automatic multi-request chunking of oversized final notes is not yet implemented. See `AI_PROVIDERS.md`, `PROVIDER_ROUTING.md`, and `INSTALLATION.md`.

## ChatGPT-assisted workflow (planned)

The user will provide relevant repository instructions and materials to ChatGPT and request notes following the repository schema and verification guidance. This mode uses the active ChatGPT session and does not read or use Local Mode API keys. Connecting a repository does not imply arbitrary code execution or automatic access to past conversations. Markdown remains the canonical format.
