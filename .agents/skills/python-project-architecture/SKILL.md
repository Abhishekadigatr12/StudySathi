---
name: python-project-architecture
description: Use when changing StudyNotes AI package structure, boundaries, or Python project configuration.
---

# Python project architecture

- Keep reusable services independent from CLI, provider, and future MCP adapters.
- Define clear inputs and outputs at module boundaries; avoid speculative abstractions.
- Prefer the standard library unless a dependency solves a stated requirement.
- Update `docs/DECISIONS.md` when a change alters an approved architectural choice.
- Stay within the active project phase.
