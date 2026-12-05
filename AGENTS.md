# Repository guidance

- Read `docs/ARCHITECTURE.md` and the relevant skill in `.agents/skills/` before making a substantial change.
- Keep the approved repository-first architecture. The core must remain independent of CLI, provider, and future MCP adapters.
- Prefer the standard library and small modules. Add dependencies only for a concrete requirement and record the decision.
- Keep credentials, real conversations, generated PDFs, and user data out of Git.
- Preserve user-provided source meaning; report unreadable or unsupported inputs rather than silently dropping them.
- Run `uv run ruff check .`, `uv run ruff format --check .`, and `uv run pytest` for code changes.
- Do not add application features outside the active project phase.
