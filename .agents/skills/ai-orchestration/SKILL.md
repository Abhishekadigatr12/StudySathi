---
name: ai-orchestration
description: Use when designing provider configuration, generation stages, retries, or model-call flow.
---

# AI orchestration

- Keep provider adapters separate from application services and note schemas.
- Use the user's own credentials; never hardcode, commit, or log keys.
- Make model, context, retry, and cost choices explicit and bounded.
- Combine logical roles when separate API calls add no real value.
- Do not make provider calls in tests unless a test explicitly requires a separately approved integration check.
