# Architecture decisions

| Decision | Choice | Reason |
|---|---|---|
| Product shape | Repository-first local project | Avoid hosting, database, and subscription costs; keep user materials local by default. |
| Workflow modes | Local BYOK and ChatGPT-assisted instructions | Support local automation and an API-key-free ChatGPT workflow as separate entry points. |
| Future MCP | Design for an adapter, do not implement it now | Keep services reusable without adding a server or MCP dependencies. |
| Canonical notes | Markdown | Editable, reviewable source for downstream PDF rendering. |
| PDF extraction | `pypdf` by default | Permissive BSD-3-Clause license; PyMuPDF's AGPL/commercial model is excluded. |
| PDF rendering | WeasyPrint in an optional dependency group | Useful HTML/CSS renderer, but Windows native dependencies require verification before it becomes a default. |
| Skills | Project-specific Agent Skills under `.agents/skills/` | Load focused guidance only when relevant; avoid copying third-party skill text. |
| Private data | Ignore `.env`, input contents, and output contents | Prevent credentials, conversations, and generated files from entering Git. |
| Local provider architecture | Provider adapters + account registry + model capability registry + routing service | Support multiple provider accounts and safe capability-aware failover without coupling the orchestration engine to vendor SDKs. |
| Provider transport | HTTPX REST adapters; no provider SDK packages | Isolate distinct API formats while avoiding six SDK dependencies and keeping mocked transport tests simple. |
| Model capability source | Provider model catalogs plus explicit per-model overrides | Catalog metadata varies; unknown capabilities must never be assumed. |
| Provider fallback | Classify failures and checkpoint each completed stage | Retry transient conditions within bounds, skip exhausted/unavailable accounts, and resume without repeating successful stages. |
| ChatGPT credential boundary | ChatGPT-assisted Mode uses the active ChatGPT session only | Local provider keys remain scoped to Local VS Code Mode. |

These decisions reflect the supplied master requirements and the subsequent explicit multi-provider architecture requirement. Changes that affect them require an explicit rationale in the decision record.
