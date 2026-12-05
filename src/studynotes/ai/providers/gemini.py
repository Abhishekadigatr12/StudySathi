"""Direct Google Gemini generateContent API adapter."""

from __future__ import annotations

import base64
from collections.abc import Iterator
from typing import Any
from urllib.parse import quote

from studynotes.ai.contracts import (
    GenerationRequest,
    ImagePart,
    Message,
    ProviderResponse,
    ProviderStreamChunk,
    TextPart,
    TokenUsage,
)
from studynotes.ai.providers.base import HttpProvider, decode_sse, normalize_models


class GeminiAdapter(HttpProvider):
    provider = "gemini"
    default_base_url = "https://generativelanguage.googleapis.com/v1beta"

    def _headers(self, api_key: str) -> dict[str, str]:
        return {"x-goog-api-key": api_key, "Content-Type": "application/json"}

    def _body(self, request: GenerationRequest) -> dict[str, Any]:
        system = []
        contents = []
        for message in request.messages:
            if message.role == "system":
                system.append(_gemini_parts(message))
            else:
                contents.append(
                    {
                        "role": "model" if message.role == "assistant" else "user",
                        "parts": _gemini_parts(message),
                    }
                )
        body: dict[str, Any] = {"contents": contents}
        if system:
            body["systemInstruction"] = {"parts": [part for group in system for part in group]}
        generation: dict[str, Any] = {}
        if request.max_output_tokens is not None:
            generation["maxOutputTokens"] = request.max_output_tokens
        if request.temperature is not None:
            generation["temperature"] = request.temperature
        if request.structured_schema is not None:
            generation["responseMimeType"] = "application/json"
            generation["responseSchema"] = request.structured_schema
        if generation:
            body["generationConfig"] = generation
        return body

    def generate(
        self, api_key: str, request: GenerationRequest, *, base_url: str | None = None
    ) -> ProviderResponse:
        url = (
            f"{(base_url or self.default_base_url).rstrip('/')}/models/"
            f"{quote(request.model, safe='')}:generateContent"
        )
        payload = self._request("POST", url, api_key, json_body=self._body(request))
        candidates = payload.get("candidates", [])
        candidate = candidates[0] if candidates and isinstance(candidates[0], dict) else {}
        content = candidate.get("content", {}) if isinstance(candidate, dict) else {}
        parts = content.get("parts", []) if isinstance(content, dict) else []
        text = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
        usage = payload.get("usageMetadata", {})
        usage = usage if isinstance(usage, dict) else {}
        return ProviderResponse(
            text,
            self.provider,
            request.model,
            TokenUsage(
                _safe_int(usage.get("promptTokenCount")),
                _safe_int(usage.get("candidatesTokenCount")),
            ),
            candidate.get("finishReason") if isinstance(candidate, dict) else None,
        )

    def stream(
        self, api_key: str, request: GenerationRequest, *, base_url: str | None = None
    ) -> Iterator[ProviderStreamChunk]:
        url = (
            f"{(base_url or self.default_base_url).rstrip('/')}/models/"
            f"{quote(request.model, safe='')}:streamGenerateContent?alt=sse"
        )
        built = self.client.build_request(
            "POST", url, headers=self._headers(api_key), json=self._body(request)
        )
        for event in decode_sse(self.client, built, self.provider):
            usage = event.get("usageMetadata", {})
            if isinstance(usage, dict) and usage:
                yield ProviderStreamChunk(
                    usage=TokenUsage(
                        _safe_int(usage.get("promptTokenCount")),
                        _safe_int(usage.get("candidatesTokenCount")),
                    )
                )
            candidates = event.get("candidates", [])
            if candidates and isinstance(candidates[0], dict):
                content = candidates[0].get("content", {})
                for part in content.get("parts", []) if isinstance(content, dict) else []:
                    if isinstance(part, dict) and isinstance(part.get("text"), str):
                        yield ProviderStreamChunk(part["text"])

    def list_models(self, api_key: str, *, base_url: str | None = None):
        url = f"{(base_url or self.default_base_url).rstrip('/')}/models"
        payload = self._request("GET", url, api_key)
        return normalize_models(self.provider, payload)


def _gemini_parts(message: Message) -> list[dict[str, Any]]:
    if isinstance(message.content, str):
        return [{"text": message.content}]
    parts = []
    for part in message.content:
        if isinstance(part, TextPart):
            parts.append({"text": part.text})
        elif isinstance(part, ImagePart):
            parts.append(
                {
                    "inlineData": {
                        "mimeType": part.media_type,
                        "data": base64.b64encode(part.data).decode("ascii"),
                    }
                }
            )
    return parts


def _safe_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None
