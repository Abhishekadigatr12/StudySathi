# Local AI providers (Phase 4)

Local VS Code Mode has a provider-neutral contract, named accounts, model discovery, a capability registry, bounded routing/failover, stage checkpoints, and local usage reports. ChatGPT-assisted Mode remains separate and does not load or use these API keys. No API calls happen during setup or tests.

## Configure accounts

1. Copy `.env.example` to `.env`; fill only the API keys for accounts you choose.
2. Copy `studynotes.example.toml` to ignored `studynotes.local.toml`.
3. Set exact provider model IDs, verify each model's capabilities, and enable the intended accounts. Use a separate `[[accounts]]` table for every named account/key. Lower numeric priority is selected first. FreeModel is listed first and exposes many model IDs under each FreeModel account/key.
4. Explicitly load dotenv when constructing config:

```python
from studynotes.ai.config import load_provider_config
from studynotes.ai.providers.registry import ProviderRegistry
from studynotes.ai.routing.capabilities import CapabilityRegistry
from studynotes.ai.routing.router import Router

config = load_provider_config("studynotes.local.toml", env_file=".env")
providers = ProviderRegistry(config)
models = CapabilityRegistry(config.model_overrides)
router = Router(providers, models)
```

`load_provider_config()` does not search for `.env` by itself. `secret_env` must be an environment-variable name; key values are not accepted in TOML. Custom config base URLs are restricted to `https://freemodel.in` so a configured provider key cannot be sent to an arbitrary host.

The Python API is synchronous. For example, construct a `GenerationRequest` with `Message` values and call `router.execute(request)`. Set `stream=True` only when the selected model's catalog or manual capability override explicitly declares `streaming`. Use `ImagePart` for image input and add `image_input` to the required capabilities. Structured requests use `structured_schema` and require the model's `structured_output` capability.

## Provider adapter coverage

| Provider | Adapter/API surface | Model discovery and capability notes |
|---|---|---|
| FreeModel | OpenAI-format `/v1/chat/completions`; base `https://freemodel.in/v1` | Authenticated `/models` catalog reports model IDs, context, per-1K price, and flags such as vision/streaming/tools. FreeModel documents per-key and account-wide limits; key rotation is not used to evade them. ([Quickstart](https://freemodel.in/docs/getting-started), [models](https://freemodel.in/docs/models), [limits](https://freemodel.in/docs/rate-limits), [vision](https://freemodel.in/docs/vision)) |
| OpenAI | Direct Chat Completions API | `/models` discovery supplies IDs, but capability and pricing overrides may be needed. ([Chat API](https://platform.openai.com/docs/api-reference/chat), [models](https://platform.openai.com/docs/api-reference/models/list)) |
| Gemini | Native `generateContent` and `streamGenerateContent` | Model catalog provides supported methods and token limits; image/audio details are model-specific. Add verified overrides for missing metadata. ([generation](https://ai.google.dev/api/generate-content), [models](https://ai.google.dev/api/models)) |
| Anthropic | Native Messages API | `/v1/models` discovers available IDs. Structured output uses the current `output_config.format` shape. ([Messages](https://docs.anthropic.com/en/api/messages), [models](https://docs.anthropic.com/en/api/models-list), [structured output](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)) |
| Groq | OpenAI-compatible `/openai/v1/chat/completions` | Uses its documented Chat Completions interface, but each model's feature support must be selected/overridden per catalog data. ([API reference](https://console.groq.com/docs/api-reference), [models](https://console.groq.com/docs/models)) |
| OpenRouter | OpenAI-shaped `/api/v1/chat/completions` | `/api/v1/models` includes model-specific modalities, supported parameters, context length, and prices. ([API overview](https://openrouter.ai/docs/api-reference/overview), [models](https://openrouter.ai/docs/api-reference/models/get-models)) |

All adapters support text generation, text deltas from documented SSE streams, image input, model discovery, normalized usage where returned, and provider health checks. Structured-output request fields are translated per provider. The normalized capability registry also records audio input/transcription, tool calling, stream support, context window, output limits, and optional cost rates; Phase 4 does not submit audio or invoke tools. Unknown required capability metadata blocks routing. OpenAI and Anthropic model catalogs often do not provide enough feature metadata for automatic inference; configure verified model overrides.

## Routing and limits

- Enabled accounts are ordered by ascending priority. An account's selected model is used unless the task explicitly requests an exact model.
- Capability, context/output limits, credentials, and local budget are checked before generation. A spending limit fails closed if cost cannot be estimated.
- FreeModel/OpenAI/Groq/OpenRouter use their verified Chat Completions request shapes; Gemini and Anthropic have isolated native formats. Similar wire shapes do not imply equal quotas, capabilities, or pricing.
- Rate limits honor `Retry-After` or `retry-after-ms`. Otherwise, bounded exponential backoff adds jitter. Retry counts and total wait are capped. If a Retry-After delay exceeds the configured maximum, the router will not retry early.
- Quota, billing, rate-limit, and outage responses skip that provider for the current route. An authentication failure may try another explicitly configured account. Invalid requests and unsupported models stop promptly. An ambiguous network timeout or interrupted partial stream is not automatically resent, to avoid unintentional duplicate charges.
- Account limits are local estimates based on configured/catalog prices and token counts; they are not provider billing controls. Accounts with a configured budget but unknown cost are ineligible. Spend totals use the current UTC calendar month.
- Model/provider changes are recorded as fallback events, with both account and model IDs. The router does not infer that different models are equivalent; compare selected models/capability overrides before enabling fallbacks.

## Checkpoints and reports

`WorkflowRunner` executes generic `StageSpec` values only; it does not implement StudyNotes synthesis. After each completed stage it atomically stores generated text, provider/model, usage, schema version, and an input fingerprint under `output/reports/checkpoints/`. A matching successful stage is reused; changed input or schema version invalidates it. Checkpoints may contain private generated text and are ignored by Git.

`UsageTracker` appends sanitized events to `output/reports/usage.jsonl` by default when created by `Router`. Reports include run/stage, provider/account/model, token usage where returned, duration, known estimated cost, normalized error category, retry/fallback event, and model change. Raw prompts, source materials, API keys, authorization headers, and raw provider error bodies are not included. A missing estimate is `null`, not zero; estimated costs are not actual provider billing.

All automated tests use synthetic credentials and mocked HTTP responses. Live API calls are not part of the test suite.

## Phase 5 analysis integration

`StudyAnalyzer(router, checkpoints)` submits structured, capability-aware stage requests through the existing router. Text chunks require text input/output; image chunks carry the original image bytes and require `image_input`. Structured output capability is required for each stage. Unsupported modalities or unreadable image references are reported rather than represented as analyzed. Stage outputs are validated before checkpoints are written; retries, fallback, token usage, cost estimates, and provider/model identity remain recorded by the Phase 4 router and usage tracker. The analyzer returns an `AnalysisResult` in memory. Phase 6 `StudyNotePipeline` consumes it through the same workflow engine, estimates input tokens for context-aware routing, validates stages before checkpointing, and returns per-stage provider/model/token details.
