# Configuration

Local Mode configuration supports multiple named accounts for FreeModel, OpenAI, Anthropic, Google Gemini, Groq, and OpenRouter. Each account selects a provider, priority, model, enabled state, optional local monthly spending limit, and a secret environment-variable name. Copy `studynotes.example.toml` to ignored `studynotes.local.toml`, select exact model IDs, verify per-model capabilities, then enable chosen accounts. Duplicate an account table to add another key/account. FreeModel is one provider with multiple models; its models are not separate accounts. Provider-level quota/rate limits are never bypassed by rotating keys. `.env.example` contains placeholders only.

Provider/model capability metadata records text, image/vision, audio input/transcription, streaming, context/output limits, structured output, and tool-calling support when known. Catalog discovery fills fields when an API exposes them; add verified model-specific overrides for missing metadata. Unknown required capabilities fail closed. Provider-specific limits and pricing are not assumed interchangeable. Reports label estimates and leave unknown costs unknown.

The ChatGPT-assisted workflow does not require this project's API key. It depends on the user explicitly supplying source materials and on the features available in the ChatGPT environment.

Load config with `load_provider_config("studynotes.local.toml", env_file=".env")` to explicitly opt into reading a dotenv file. The loader does not search for `.env` implicitly. Secrets stay in environment variables; config values contain only their variable names. Usage events and successful stage outputs are written under ignored `output/reports/`. ChatGPT-assisted Mode does not load these keys or borrow Local Mode accounts.
