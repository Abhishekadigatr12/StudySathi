# Multi-provider routing and failover design

**Status:** Phase 4 provider infrastructure is implemented. Local VS Code Mode only. ChatGPT-assisted Mode continues to use the active ChatGPT session and never borrows these API keys. The final study-note generation pipeline is not part of this phase.

## Approach

Use provider adapters plus a shared capability-aware routing service. A single OpenAI-compatible client would be smaller, but would blur provider-specific quota, auth, model capability, pricing, and error behavior. Putting provider checks directly in orchestration would couple every stage to vendor details. The adapter/registry/router split centralizes failover policy while keeping each vendor integration replaceable.

## Components and contracts

1. **Provider adapter** — a small provider-specific boundary that accepts a normalized generation request and returns normalized content, model identity, usage, and provider request metadata. It translates vendor SDK responses and exceptions; it does not choose fallback policy.
2. **Provider registry** — builds adapters from local account configuration. Each account has a stable local ID, provider, secret reference, enabled flag, priority, model preference, and optional spending limit. Multiple account IDs may point to one provider.
3. **Model capability registry** — records metadata by provider and model ID: accepted input modalities (text, image/vision, audio), output modalities, context/input/output limits, structured-output support, and any other routing requirements. Pricing metadata is optional, timestamped, and provider/model-specific. Unknown capability metadata fails closed when a task requires that capability.
4. **Routing service** — filters enabled accounts by credential availability, local spending budget, model capability, and provider eligibility; then orders the remaining candidates by configured priority and model preference. A requested model must be honored or an explicit configured fallback used and reported.
5. **Shared orchestration engine** — requests a compatible route for each stage and consumes normalized results. Vendor SDK code never leaks into the stage engine.
6. **Run checkpoint and report store** — persists successful stage outputs and sanitized attempt metadata under the ignored local run area in `output/reports/`.

Provider adapters in scope are FreeModel, OpenAI, Anthropic, Google Gemini, Groq, and OpenRouter, including multiple named accounts. FreeModel is one gateway provider with multiple model IDs; it is not one account per model. Adapter-specific REST formats normalize authentication, discovery, usage, streaming, structured outputs, retry headers, and errors. HTTPX provides the shared transport without vendor SDK dependencies. FreeModel and OpenRouter catalogs expose pricing/capability metadata; other providers may require verified model overrides.

## Illustrative local configuration

Copy `studynotes.example.toml` to ignored `studynotes.local.toml` for the supported configuration syntax:

```toml
[[accounts]]
id = "openai-personal"
provider = "openai"
secret_env = "STUDYNOTES_OPENAI_PERSONAL"
enabled = true
priority = 10
model = "<provider model id>"
monthly_spend_limit_usd = 5.00

[[accounts]]
id = "anthropic-work"
provider = "anthropic"
secret_env = "STUDYNOTES_ANTHROPIC_WORK"
enabled = true
priority = 20
model = "<provider model id>"
```

Add one named account entry per key and provider account. API keys remain in environment variables; config stores only variable names. The loader reads `.env` only when explicitly passed. Never put credentials in the repository, reports, exceptions, URLs, or logs.

## Eligibility and capability matching

Each stage declares required inputs and output features before routing. A model is eligible only when its known capability record covers those requirements and its context/output limits can contain the request. For example, an image-bearing stage cannot route to a text-only model. Unknown support is not treated as support. If no configured account/model satisfies the requirements, return a clear capability/configuration error without making a provider call.

Configured priority is applied after capability and eligibility checks. Explicit model selection wins within that candidate's constraints. Failover reports identify both models and the triggering error; the system does not infer quality equivalence across providers.

## Failure classification and retry policy

Provider adapters normalize vendor errors into these categories before routing decides what to do:

| Category | Typical action |
|---|---|
| Temporary rate limit | Honor valid `Retry-After` or `retry-after-ms`. Otherwise use bounded exponential backoff with jitter. Retry only up to configured attempt and total-wait caps; never retry earlier than the server deadline. Then skip the provider for this route. |
| Exhausted quota, prepaid credits, or provider spending limit | Do not repeat the request or rotate keys at the same provider to bypass limits. Skip that provider for this route and try the next distinct provider. |
| Local configured spending limit reached | Exclude the account before sending the request. Estimates are conservative and marked as estimates; provider-side charges may differ. |
| Authentication or permission failure | Do not retry the same credential. Record the account and sanitized error, then try another explicitly configured account if eligible. |
| Invalid request or unsupported request shape | Fail promptly and surface the request/provider detail. Do not loop or hide a client bug by repeatedly switching providers. Capability checks should prevent known unsupported requests before sending. |
| Provider outage, timeout, or transient network failure | A known outage response skips the provider and starts a short in-memory cooldown. An ambiguous timeout or partial stream is not automatically resubmitted, to avoid duplicate charges. |
| Unknown failure | Bound attempts, preserve the normalized error, and avoid assuming it is a quota or outage. |

HTTP status alone is insufficient: a rate-limit response and a billing quota response may share a status code. Adapters must inspect provider error codes and structured response details. Retry logic must be injectable for deterministic tests (clock, sleeper, and jitter source) and must never log secret headers or key values.

## Checkpointing and reports

After each generic or Phase 5 analysis stage completes, persist its output atomically with run ID, input fingerprint, stage/schema version, provider, model, and usage. If a stage fails over, resume that stage from its input and keep earlier successful stages. Changed input or schema invalidates the corresponding checkpoint.

The per-run report records provider/account, model, stage, token counts when returned, estimated cost and pricing timestamp, normalized error category, retry/fallback events, and model changes. Missing usage/pricing remains explicitly unknown. Prompts, source contents, keys, authorization headers, and raw provider bodies are excluded. Phase 5 uses these generic checkpoints and reports for source-analysis stages; final note generation remains later work.

## Required tests for the Local AI phase

Use fake adapters and synthetic data; no real API key, paid call, or live provider is required for unit tests.

- Provider adapter normalization and registry selection, including multiple accounts and configured priority.
- Disabled accounts, missing credentials, local spend caps, exhausted quotas, and quota reset/cooldown behavior.
- Rate limits with `Retry-After` in both supported forms; bounded exponential backoff/jitter; exhausted retry budget and no repeated unnecessary calls.
- Authentication errors not retried on the same account; malformed/invalid requests fail without unbounded retries or misleading provider switching.
- Service outage/timeout fallback and cooldown behavior.
- Capability mismatches for image, audio, context size, and structured output; verify no incompatible provider request is sent.
- Provider failover preserves earlier successful stages and resumes only the interrupted stage; changed input invalidates dependent results.
- Usage/failover reports include provider/model, token usage, cost known/unknown, errors, and fallback events while redacting keys.
- Explicit reporting of model change and any configured quality-tier downgrade.
