"""Direct Anthropic Messages API adapter."""

from __future__ import annotations

import base64
from collections.abc import Iterator
from typing import Any

from studynotes.ai.contracts import (
    GenerationRequest,
    ImagePart,
    Message,
    ProviderResponse,
    ProviderStreamChunk,
    TextPart,
    TokenUsage,
)
from studynotes.ai.providers.base import HttpProvider, _text_content, decode_sse, normalize_models


class AnthropicAdapter(HttpProvider):
    provider = "anthropic"
    default_base_url = "https://api.anthropic.com/v1"

    def _headers(self, api_key: str) -> dict[str, str]:
        return {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }

    def _body(self, request: GenerationRequest) -> dict[str, Any]:
        system: list[str] = []
        messages = []
        for message in request.messages:
            if message.role == "system":
                system.append(_message_text(message))
                continue
            messages.append(
                {
                    "role": "assistant" if message.role == "assistant" else "user",
                    "content": _anthropic_parts(message),
                }
            )
        body: dict[str, Any] = {
            "model": request.model,
            "max_tokens": request.max_output_tokens or 1024,
            "messages": messages,
        }
        if system:
            body["system"] = "\n".join(system)
        if request.temperature is not None:
            body["temperature"] = request.temperature
        if request.structured_schema is not None:
            body["output_config"] = {
                "format": {"type": "json_schema", "schema": request.structured_schema}
            }
        return body

    def generate(
        self, api_key: str, request: GenerationRequest, *, base_url: str | None = None
    ) -> ProviderResponse:
        url = f"{(base_url or self.default_base_url).rstrip('/')}/messages"
        payload = self._request("POST", url, api_key, json_body=self._body(request))
        usage = payload.get("usage", {})
        content = payload.get("content", [])
        return ProviderResponse(
            _text_content(content),
            self.provider,
            str(payload.get("model", request.model)),
            TokenUsage(
                _safe_int(usage.get("input_tokens")) if isinstance(usage, dict) else None,
                _safe_int(usage.get("output_tokens")) if isinstance(usage, dict) else None,
            ),
            payload.get("stop_reason"),
        )

    def stream(
        self, api_key: str, request: GenerationRequest, *, base_url: str | None = None
    ) -> Iterator[ProviderStreamChunk]:
        url = f"{(base_url or self.default_base_url).rstrip('/')}/messages"
        body = self._body(request)
        body["stream"] = True
        built = self.client.build_request("POST", url, headers=self._headers(api_key), json=body)
        for event in decode_sse(self.client, built, self.provider):
            if event.get("type") == "message_start":
                message = event.get("message", {})
                usage = message.get("usage", {}) if isinstance(message, dict) else {}
                if isinstance(usage, dict):
                    yield ProviderStreamChunk(
                        usage=TokenUsage(
                            _safe_int(usage.get("input_tokens")),
                            _safe_int(usage.get("output_tokens")),
                        )
                    )
            elif event.get("type") == "message_delta":
                delta = event.get("delta", {})
                usage = event.get("usage", {})
                if isinstance(usage, dict):
                    yield ProviderStreamChunk(
                        usage=TokenUsage(None, _safe_int(usage.get("output_tokens"))),
                        finish_reason=delta.get("stop_reason") if isinstance(delta, dict) else None,
                    )
            elif event.get("type") == "content_block_delta":
                delta = event.get("delta", {})
                if isinstance(delta, dict) and isinstance(delta.get("text"), str):
                    yield ProviderStreamChunk(delta["text"])

    def list_models(self, api_key: str, *, base_url: str | None = None):
        url = f"{(base_url or self.default_base_url).rstrip('/')}/models"
        payload = self._request("GET", url, api_key, params={"limit": "100"})
        return normalize_models(self.provider, payload)


def _anthropic_parts(message: Message) -> list[dict[str, Any]]:
    if isinstance(message.content, str):
        return [{"type": "text", "text": message.content}]
    parts = []
    for part in message.content:
        if isinstance(part, TextPart):
            parts.append({"type": "text", "text": part.text})
        elif isinstance(part, ImagePart):
            parts.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": part.media_type,
                        "data": base64.b64encode(part.data).decode("ascii"),
                    },
                }
            )
    return parts


def _message_text(message: Message) -> str:
    if isinstance(message.content, str):
        return message.content
    return "\n".join(part.text for part in message.content if isinstance(part, TextPart))


def _safe_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None
