---
name: chatgpt-export-parser
description: Use when working on ChatGPT conversation export formats and their message ordering.
---

# ChatGPT export handling

- Treat exports as user-provided files; never assume account access or fetch history.
- Preserve conversation identity, message order, roles, and relevant timestamps/metadata.
- Handle missing, malformed, and branching message structures explicitly.
- Keep content distinct from export metadata and report unsupported structures.
- Use synthetic test data and avoid copying private conversation contents into fixtures.
