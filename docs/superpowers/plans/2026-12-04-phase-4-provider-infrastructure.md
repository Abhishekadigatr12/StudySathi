# Phase 4 Provider Infrastructure Implementation Plan

> **For agentic workers:** Execute inline, one task at a time, using TDD.

**Goal:** Implement Local VS Code Mode provider accounts, capability-aware routing/failover, usage reporting, and resumable generic stages for FreeModel, OpenAI, Gemini, Anthropic, Groq, and OpenRouter.

**Architecture:** Keep vendor REST formats in isolated adapters behind normalized provider contracts. Use one HTTPX transport, explicit account/model configuration, a fail-closed capability registry, and a stage runner that checkpoints successful outputs locally. ChatGPT-assisted Mode remains separate.

**Tech Stack:** Python 3.11+, HTTPX, TOML, pytest, Ruff, uv.

**Spec:** `docs/PROVIDER_ROUTING.md` and the supplied Phase 4 prompt.

## Global Constraints

- Local Mode only; no ChatGPT key reuse and no MCP.
- Preserve all Phase 3 ingestion behavior.
- Never put API keys in Git, logs, exceptions, or reports.
- Do not rotate accounts to bypass limits; bound retries and fail over only under eligible classified errors.
- No NVIDIA integration, note-generation pipeline, live-key tests, or unverified capability assumptions.
- Keep dependencies minimal and Windows-compatible.

## Review Focus

- Provider error bodies or transport exceptions contain credentials: report only sanitized categories/details.
- A transient 429 has a server Retry-After deadline: cap delays while honoring eligible retry times.
- Discovery metadata is incomplete or inconsistent: unknown required capability must reject the route.
- A completed stage exists but upstream input changed: fingerprint mismatch must invalidate that stage.
- A request times out after submission: mark outcome uncertain and avoid an unbounded duplicate submission.

---

### Task 1: Normalized contracts, configuration, and secrets

Add tested provider/account/model/request/response/error contracts; parse local TOML account and model overrides; resolve keys only from environment variables. Add HTTPX as a direct dependency and remove the unused OpenAI SDK if no code requires it.

### Task 2: Model discovery and provider adapters

Add FreeModel, OpenAI, Gemini, Anthropic, Groq, and OpenRouter isolated REST adapters. Normalize model catalogs and requests/responses, support documented text/image/structured/streaming surfaces where verified, and classify provider errors without retaining raw secret-bearing payloads.

### Task 3: Capability registry and routing/failover

Filter accounts/models by enablement, credential, explicit capability, context/output limits, and local spending limits. Honor priorities. Retry transient rate limits within bounded Retry-After/backoff policy; fall back only for eligible failures and report model changes.

### Task 4: Usage, cost estimates, and sanitized reports

Persist normalized attempts, usage, duration, known estimates, errors, and fallback events locally. Keep unknown costs unknown and ensure reports never contain secrets.

### Task 5: Checkpoints and stage resume

Add atomic local checkpoints keyed by run, stage, schema version, and input fingerprint. Resume matching completed stages and preserve them across provider failover/interruption.

### Task 6: Integration, docs, and verification

Update configuration example, security, architecture, installation, provider research, and roadmap docs. Run Phase 3 and Phase 4 tests, Ruff, formatting, and lock validation; stop before Phase 5.
