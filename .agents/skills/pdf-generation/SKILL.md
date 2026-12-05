---
name: pdf-generation
description: Use when planning or implementing PDF export, formatting, or renderer selection.
---

# PDF generation

- Treat Markdown as canonical; render from it rather than maintaining a separate content source.
- Keep rendering isolated behind a small boundary so the renderer can be replaced.
- Check licensing and native OS requirements before adding a renderer to default dependencies.
- Preserve readable hierarchy, links, code, tables, equations, and page numbering where supported.
- Report conversion failures and retain the Markdown output.
