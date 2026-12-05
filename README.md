# StudyNotes AI

StudySathi analyzes user-provided study materials and creates structured, source-grounded notes. It supports Local VS Code Mode with user-configured provider keys and a separate ChatGPT-assisted workflow. Repository setup, ingestion, multi-provider routing, resumable source analysis, note generation, verification, Markdown export, and local CLI are implemented.

## Project status

Phases 2 through 6.5 are implemented. There is no MCP server. Markdown export is built in; PDF export uses the optional WeasyPrint extra and Windows native dependencies. Automated tests use synthetic data and make no provider calls.

## Development setup

Install [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer, then run:

```powershell
uv sync --all-groups
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

PDF rendering is optional; see [Installation](docs/INSTALLATION.md).

Copy `.env.example` to `.env` and `studynotes.example.toml` to `studynotes.local.toml`, then configure selected credentials and enabled models. Run `uv run studysathi run --detail standard`. See [CLI workflows](docs/WORKFLOWS.md) for resume, PDF, budget, and Windows PowerShell commands.

## Repository guide

- `chatgpt/` contains instructions for the ChatGPT-assisted workflow.
- `docs/` records the architecture, safety decisions, and research.
- `.agents/skills/` contains concise, task-scoped skills.
- `input/` is for local study materials; `output/` is for generated artifacts. Their contents are ignored by Git.

See [Architecture](docs/ARCHITECTURE.md), [Security](docs/SECURITY.md), [Repository research](docs/RESEARCHED_REPOSITORIES.md), and [Local AI providers](docs/AI_PROVIDERS.md). The [roadmap](docs/ROADMAP.md) describes later phases.
