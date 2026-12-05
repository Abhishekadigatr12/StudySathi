---
name: document-ingestion
description: Use when designing or changing supported study-material ingestion and extraction.
---

# Document ingestion

- Accept only explicitly supplied files and identify unsupported formats clearly.
- Preserve useful order, metadata, page/slide boundaries, and source references.
- Report unreadable or partially extracted content; never silently skip it.
- Keep raw source material local and avoid logging its contents.
- Use synthetic fixtures in tests, never private conversations or documents.
