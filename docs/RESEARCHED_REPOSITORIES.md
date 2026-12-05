# Researched repositories

Research checked repository descriptions, relevant manifests/specifications, and license metadata on 2026-12-04. No reference repository was cloned and no third-party source, prompt, or skill text was copied into this project. License summaries are for component selection, not legal advice; check component-specific notices before future reuse.

| Repository | Purpose and license | Decision and selected component |
|---|---|---|
| [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) | Cross-agent coding practices and skills; MIT. Codex manifest declares `skills/` and a lifecycle-hook file. | Candidate Codex plugin for minimal implementation guidance. Manifest and three hook registrations reviewed; see plugin review below. No code copied. |
| [obra/superpowers](https://github.com/obra/superpowers) | Agent workflow skills for planning, implementation, testing, and debugging; MIT. | Candidate Codex plugin to provide reusable development workflows. Codex manifest declares its skills and `hooks: {}`. Its repository also contains a SessionStart shell hook for other plugin hosts; no source copied. |
| [openai/plugins](https://github.com/openai/plugins) | Codex plugin examples and packaging conventions; repository/plugin licenses depend on component. | Use only as a reference for `.codex-plugin/plugin.json`, skills, and optional plugin surfaces. No dependency or cloned code. |
| [agentskills/agentskills](https://github.com/agentskills/agentskills) | Open Agent Skills format; Apache-2.0 for code/specification and CC-BY-4.0 for documentation. | Adopt the required `SKILL.md` with YAML frontmatter and optional supporting files. Project skills are newly authored. |
| [anthropics/skills](https://github.com/anthropics/skills) | Anthropic-oriented skill examples; many are Apache-2.0, but some bundled document skills declare additional service terms and restrictions. | Inspiration only. Do not copy; use the Agent Skills specification and author focused project-specific guidance. |
| [astral-sh/uv](https://github.com/astral-sh/uv) | Python package/environment manager; MIT or Apache-2.0. | Adopt as the project manager, not as a runtime library. |
| [astral-sh/ruff](https://github.com/astral-sh/ruff) | Python linter and formatter; MIT. | Adopt as a development dependency and configure in `pyproject.toml`. |
| [pytest-dev/pytest](https://github.com/pytest-dev/pytest) | Python testing framework; MIT. | Adopt as a development dependency with `tests/` discovery configured. |
| [pymupdf/PyMuPDF](https://github.com/pymupdf/PyMuPDF) | PDF toolkit; AGPL-3.0 or commercial license. | Reject from default dependencies due to licensing obligations; evaluate separately only if requirements exceed pypdf. |
| [py-pdf/pypdf](https://github.com/py-pdf/pypdf) | Pure-Python PDF library; BSD-3-Clause. | Adopt for planned PDF text extraction and basic manipulation. |
| [python-openxml/python-docx](https://github.com/python-openxml/python-docx) | Word DOCX file creation and extraction; MIT. | Adopt for planned DOCX ingestion. |
| [scanny/python-pptx](https://github.com/scanny/python-pptx) | PowerPoint Open XML document support; MIT. | Adopt for planned PPTX ingestion. |
| [Kozea/WeasyPrint](https://github.com/Kozea/WeasyPrint) | HTML/CSS document-to-PDF renderer; BSD-3-Clause. | Keep optional under the `pdf` dependency group until Windows package and native-library installation are verified. |

## Plugin review (not installed)

- **Ponytail 5.3.3:** its Codex manifest points to `hooks/claude-codex-hooks.json`. The reviewed file registers Node commands at `SessionStart`, `SubagentStart`, and `UserPromptSubmit`. The activation hook sets an active-mode flag, injects the Ponytail ruleset, and can build a short repository map. The subagent hook injects the active rules into new subagents. The prompt hook reads submitted prompt text to recognize Ponytail commands and stores mode state/configuration. These hooks execute local code and write local state, so they require the user's explicit trust decision before activation. [Manifest](https://raw.githubusercontent.com/DietrichGebert/ponytail/main/.codex-plugin/plugin.json), [hook registrations](https://raw.githubusercontent.com/DietrichGebert/ponytail/main/hooks/claude-codex-hooks.json), [activation source](https://raw.githubusercontent.com/DietrichGebert/ponytail/main/hooks/ponytail-activate.js), [subagent source](https://raw.githubusercontent.com/DietrichGebert/ponytail/main/hooks/ponytail-subagent.js), [prompt hook source](https://raw.githubusercontent.com/DietrichGebert/ponytail/main/hooks/ponytail-mode-tracker.js).
- **Superpowers 7.0.2:** its Codex manifest identifies the plugin as MIT-licensed, exposes `skills/`, and declares `hooks: {}`. The repository also has a SessionStart shell hook that reads `skills/using-superpowers/SKILL.md` and emits it as session context, via a cross-platform wrapper; it does not declare that hook in the Codex manifest reviewed here. No hook has been trusted or enabled. [Manifest](https://raw.githubusercontent.com/obra/superpowers/main/.codex-plugin/plugin.json), [hook wrapper](https://raw.githubusercontent.com/obra/superpowers/main/hooks/run-hook.cmd), [SessionStart source](https://raw.githubusercontent.com/obra/superpowers/main/hooks/session-start).

Plugin installation is pending. The local Codex CLI is present (0.173.0-alpha.4.1), but installation changes user-level Codex plugin/marketplace state. Ponytail hook trust is explicitly not approved. Ask before installing or enabling plugins; never treat initial repository approval as approval to trust hooks.

## Dependency notes

- Current runtime: HTTPX provides the shared provider REST transport; python-dotenv supports explicitly selected local dotenv loading; pypdf, python-docx, python-pptx, and markdown-it-py support ingestion and Markdown workflows. No vendor-specific AI SDKs are installed.
- Optional: WeasyPrint in the `pdf` extra, pending Windows native-dependency verification.
- Development: pytest and Ruff; uv manages the environment and lock file.
- PyMuPDF is deliberately excluded. No image or audio processing SDK is included; image inputs are exposed as source references for future multimodal consumers. MCP remains unimplemented.
- FreeModel, OpenAI, Groq, and OpenRouter use isolated Chat Completions adapters where their official request formats document compatibility; Gemini and Anthropic use native REST shapes. Shared API shape is not treated as equivalent quotas, prices, or model capabilities. See `docs/AI_PROVIDERS.md` for official API sources and adapter limits.
