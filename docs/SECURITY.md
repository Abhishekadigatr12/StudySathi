# Security and privacy

- Keep `.env`, API keys, real conversations, source documents, generated PDFs, and reports out of Git.
- Add only synthetic examples and fixtures to version control.
- Materials are user supplied; do not assume account access or upload them automatically.
- Provider calls must be explicit and use the user's own credentials.
- Never log secrets. Report file errors without dumping private document contents.
- Provider secrets are read only from environment variables named in local config. `.env` is loaded only when explicitly passed to the config loader. Provider credentials stay in HTTP headers, never URLs, source, exceptions, checkpoints, or usage reports.
- `output/reports/usage.jsonl` and stage checkpoints contain metadata and generated stage outputs; both are local and ignored by Git. Checkpoints can include generated text, so treat the local output directory as private user data.
- Custom API base URLs from provider config are restricted to the official FreeModel HTTPS host to avoid sending a configured provider key to an arbitrary endpoint.
- Treat third-party plugins, hooks, and skills as executable or influential code: inspect manifests and implementation before installation or trust.

The ignore rules cover `.env*` except `.env.example`, all contents below `input/` and `output/` except `.gitkeep`, and common generated Python artifacts.
