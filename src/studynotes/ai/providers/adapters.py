"""Construct supported provider adapters without leaking vendor logic."""

from __future__ import annotations

import httpx

from studynotes.ai.providers.anthropic import AnthropicAdapter
from studynotes.ai.providers.gemini import GeminiAdapter
from studynotes.ai.providers.openai_compatible import (
    FreeModelAdapter,
    GroqAdapter,
    OpenAIAdapter,
    OpenRouterAdapter,
)

ADAPTERS = {
    "freemodel": FreeModelAdapter,
    "openai": OpenAIAdapter,
    "gemini": GeminiAdapter,
    "anthropic": AnthropicAdapter,
    "groq": GroqAdapter,
    "openrouter": OpenRouterAdapter,
}


def create_provider_adapter(provider: str, *, client: httpx.Client | None = None):
    try:
        return ADAPTERS[provider.lower()](client=client)
    except KeyError as exc:
        raise ValueError("Unsupported AI provider.") from exc
