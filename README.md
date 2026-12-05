# StudyNotes AI

StudyNotes AI is a repository-first project for analyzing user-provided study materials and, in a later phase, turning them into structured notes and PDFs. It supports Local VS Code Mode with user-configured provider keys and a separate ChatGPT-assisted workflow. Repository setup, ingestion, multi-provider routing, resumable source analysis, and usage reporting are implemented. Final study-note generation and PDF export remain planned.

## Project status

Phases 2–4 are implemented. There is no CLI, final AI note-generation pipeline, PDF export, or MCP server yet. Local Mode adapters require user-supplied credentials and model capability configuration; automated tests make no provider calls.

## Development setup

Install [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer, then run:

```powershell
uv sync --all-groups
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

WeasyPrint is an optional `pdf` dependency group. On Windows, install and verify its native dependencies before using that group; see [Installation](docs/INSTALLATION.md).

## Repository guide

- `chatgpt/` contains instructions for the future ChatGPT-assisted workflow.
- `docs/` records the architecture, safety decisions, and research.
- `.agents/skills/` contains concise, task-scoped skills.
- `input/` is for local study materials; `output/` is for generated artifacts. Their contents are ignored by Git.

See [Architecture](docs/ARCHITECTURE.md), [Security](docs/SECURITY.md), and [Repository research](docs/RESEARCHED_REPOSITORIES.md).

See [Local AI providers](docs/AI_PROVIDERS.md) for configuration, adapter coverage, failover, checkpoints, costs, and limitations. The [roadmap](docs/ROADMAP.md) describes later phases.
