"""OpenAI Chat Completions adapters for verified compatible gateways."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from studynotes.ai.contracts import GenerationRequest, ProviderResponse, ProviderStreamChunk
from studynotes.ai.providers.base import (
    HttpProvider,
    _openai_response,
    _openai_stream,
    _structured_compatible,
    compatible_messages,
)


class OpenAICompatibleAdapter(HttpProvider):
    endpoint = "/chat/completions"

    def _body(self, request: GenerationRequest) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": request.model,
            "messages": compatible_messages(request.messages),
        }
        if request.max_output_tokens is not None:
            body["max_tokens"] = request.max_output_tokens
        if request.temperature is not None:
            body["temperature"] = request.temperature
        response_format = _structured_compatible(request)
        if response_format:
            body["response_format"] = response_format
        return body

    def generate(
        self, api_key: str, request: GenerationRequest, *, base_url: str | None = None
    ) -> ProviderResponse:
        url = f"{(base_url or self.default_base_url).rstrip('/')}{self.endpoint}"
        payload = self._request("POST", url, api_key, json_body=self._body(request))
        response = _openai_response(self.provider, request, payload)
        return ProviderResponse(
            response.text,
            response.provider,
            response.model,
            response.usage,
            response.finish_reason,
            response.duration_seconds,
        )

    def stream(
        self, api_key: str, request: GenerationRequest, *, base_url: str | None = None
    ) -> Iterator[ProviderStreamChunk]:
        url = f"{(base_url or self.default_base_url).rstrip('/')}{self.endpoint}"
        yield from _openai_stream(
            self.provider, self.client, url, self._headers(api_key), self._body(request)
        )


class FreeModelAdapter(OpenAICompatibleAdapter):
    provider = "freemodel"
    default_base_url = "https://freemodel.in/v1"


class OpenAIAdapter(OpenAICompatibleAdapter):
    provider = "openai"
    default_base_url = "https://api.openai.com/v1"


class GroqAdapter(OpenAICompatibleAdapter):
    provider = "groq"
    default_base_url = "https://api.groq.com/openai/v1"


class OpenRouterAdapter(OpenAICompatibleAdapter):
    provider = "openrouter"
    default_base_url = "https://openrouter.ai/api/v1"
