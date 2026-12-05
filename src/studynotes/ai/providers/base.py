"""Shared HTTP, error normalization, catalog parsing, and streaming helpers."""

from __future__ import annotations

import base64
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from studynotes.ai.contracts import (
    CostRates,
    FailureCategory,
    GenerationRequest,
    ImagePart,
    Message,
    ModelCapabilities,
    ModelInfo,
    ProviderFailure,
    ProviderResponse,
    ProviderStreamChunk,
    TextPart,
    TokenUsage,
)


def parse_retry_after(value: str | None, *, now: datetime | None = None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC)
            current = now or datetime.now(UTC)
            return max(0.0, (parsed - current).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None


def classify_error(provider: str, response: httpx.Response) -> ProviderFailure:
    try:
        body = response.json()
    except (ValueError, json.JSONDecodeError):
        body = {}
    error: Any = body.get("error", body) if isinstance(body, dict) else {}
    if not isinstance(error, dict):
        error = {}
    code = str(error.get("code", "")).lower()
    kind = str(error.get("type", "")).lower()
    status = response.status_code
    if status in {401, 403}:
        category, label = (
            FailureCategory.AUTHENTICATION,
            "provider rejected credentials or permissions",
        )
    elif status == 402 or any(term in f"{code} {kind}" for term in ("billing", "credit")):
        category, label = FailureCategory.BILLING_LIMIT, "provider billing limit reached"
    elif status == 429 and any(
        term in f"{code} {kind}"
        for term in (
            "insufficient_quota",
            "quota_exceeded",
            "billing_hard_limit",
            "credits_exhausted",
        )
    ):
        category, label = FailureCategory.QUOTA_EXHAUSTED, "provider quota is exhausted"
    elif status == 429:
        category, label = FailureCategory.RATE_LIMIT, "provider rate limit reached"
    elif any(term in f"{code} {kind}" for term in ("model_not_found", "unsupported_model")):
        category, label = FailureCategory.UNSUPPORTED, "provider model is unavailable"
    elif status in {400, 413, 422}:
        category, label = FailureCategory.INVALID_REQUEST, "provider rejected the request"
    elif status == 404:
        category, label = FailureCategory.UNSUPPORTED, "provider model or endpoint is unavailable"
    elif status in {408, 500, 502, 503, 504, 529}:
        category, label = FailureCategory.OUTAGE, "provider service is temporarily unavailable"
    else:
        category, label = FailureCategory.UNKNOWN, "provider request failed"
    retry_after = parse_retry_after(response.headers.get("Retry-After"))
    if retry_after is None:
        retry_after_ms = parse_retry_after(response.headers.get("retry-after-ms"))
        retry_after = retry_after_ms / 1000 if retry_after_ms is not None else None
    return ProviderFailure(
        category,
        f"{provider}: {label}.",
        status_code=status,
        retry_after=retry_after,
    )


def normalize_models(provider: str, payload: Any) -> tuple[ModelInfo, ...]:
    if not isinstance(payload, dict):
        raise ProviderFailure(
            FailureCategory.UNKNOWN, f"{provider}: invalid model catalog response."
        )
    rows = payload.get("data", payload.get("models", []))
    if not isinstance(rows, list):
        raise ProviderFailure(
            FailureCategory.UNKNOWN, f"{provider}: invalid model catalog response."
        )
    models: list[ModelInfo] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        model_id = row.get("id") or row.get("name")
        if not isinstance(model_id, str) or not model_id:
            continue
        if model_id.startswith("models/"):
            model_id = model_id.removeprefix("models/")
        models.append(ModelInfo(provider, model_id, _model_capabilities(row), {}))
    return tuple(models)


def _model_capabilities(row: dict[str, Any]) -> ModelCapabilities:
    architecture = row.get("architecture") if isinstance(row.get("architecture"), dict) else {}
    raw_inputs = row.get("input_modalities", architecture.get("input_modalities", []))
    raw_outputs = row.get("output_modalities", architecture.get("output_modalities", []))
    declared = row.get("capabilities", [])
    if isinstance(declared, dict):
        declared = [key for key, enabled in declared.items() if enabled is True]
    parameters = row.get("supported_parameters", [])
    inputs = {_normalize_modality(value, "input") for value in _as_list(raw_inputs)}
    outputs = {_normalize_modality(value, "output") for value in _as_list(raw_outputs)}
    for capability in _as_list(declared):
        normalized = _normalize_modality(capability, "input")
        if normalized in {"image_input", "audio_input", "text_input"}:
            inputs.add(normalized)
        elif normalized in {"text_output", "audio_output"}:
            outputs.add(normalized)
    pricing = row.get("pricing", {}) if isinstance(row.get("pricing"), dict) else {}
    methods = set(_as_list(row.get("supportedGenerationMethods")))
    if row.get("type") == "chat" or "generateContent" in methods:
        inputs.add("text_input")
        outputs.add("text_output")
    if "audio" in inputs and ("audio_transcription" in declared or "transcription" in declared):
        outputs.add("text_output")
    costs = CostRates(
        input_per_million=_catalog_price(pricing, "input"),
        output_per_million=_catalog_price(pricing, "output"),
        currency="USD",
        observed_at=datetime.now(UTC).isoformat() if pricing else None,
    )
    limit = row.get("top_provider", {}) if isinstance(row.get("top_provider"), dict) else {}
    return ModelCapabilities(
        input_modalities=frozenset(inputs),
        output_modalities=frozenset(outputs),
        structured_output=("response_format" in parameters or "structured_output" in declared)
        if parameters or declared
        else None,
        tool_calling=("tools" in parameters or "tools" in declared)
        if parameters or declared
        else None,
        streaming=("streaming" in declared) if declared else None,
        audio_transcription=("audio_transcription" in declared or "transcription" in declared)
        if declared
        else None,
        context_window=_as_int(
            row.get("context_length", row.get("inputTokenLimit", row.get("context_window")))
        ),
        max_output_tokens=_as_int(
            row.get(
                "max_output_tokens", row.get("outputTokenLimit", limit.get("max_completion_tokens"))
            )
        ),
        costs=costs,
    )


def _normalize_modality(value: Any, default_kind: str) -> str:
    modality = str(value).lower()
    if modality in {"image", "vision"}:
        return "image_input"
    if modality == "audio":
        return "audio_input" if default_kind == "input" else "audio_output"
    if modality == "text":
        return f"text_{default_kind}"
    return modality


def _as_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        return [value]
    return []


def _as_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _price_per_million(value: Any) -> float | None:
    try:
        return float(value) * 1_000_000 if value is not None else None
    except (TypeError, ValueError):
        return None


def _catalog_price(pricing: dict[str, Any], direction: str) -> float | None:
    per_million = pricing.get(f"{direction}_per_million")
    if per_million is not None:
        try:
            return float(per_million)
        except (TypeError, ValueError):
            return None
    per_thousand = pricing.get(f"{direction}_per_1k")
    if per_thousand is None:
        per_thousand = pricing.get("input_per_1k" if direction == "input" else "output_per_1k")
    if per_thousand is not None:
        try:
            return float(per_thousand) * 1000
        except (TypeError, ValueError):
            return None
    token_key = "prompt" if direction == "input" else "completion"
    return _price_per_million(pricing.get(token_key))


def compatible_messages(messages: tuple[Message, ...]) -> list[dict[str, Any]]:
    normalized = []
    for message in messages:
        content = message.content
        if isinstance(content, tuple):
            parts: list[dict[str, Any]] = []
            for part in content:
                if isinstance(part, TextPart):
                    parts.append({"type": "text", "text": part.text})
                elif isinstance(part, ImagePart):
                    encoded = base64.b64encode(part.data).decode("ascii")
                    parts.append(
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{part.media_type};base64,{encoded}"},
                        }
                    )
            content = parts
        normalized.append({"role": message.role, "content": content})
    return normalized


def decode_sse(
    client: httpx.Client, request: httpx.Request, provider: str
) -> Iterator[dict[str, Any]]:
    try:
        with client.stream(
            request.method, request.url, headers=request.headers, content=request.content
        ) as response:
            if not response.is_success:
                response.read()
                raise classify_error(provider, response)
            data_lines: list[str] = []
            for line in response.iter_lines():
                if line.startswith("data:"):
                    data_lines.append(line[5:].strip())
                elif not line and data_lines:
                    data = "\n".join(data_lines)
                    data_lines.clear()
                    if data == "[DONE]":
                        break
                    try:
                        value = json.loads(data)
                    except ValueError:
                        continue
                    if isinstance(value, dict):
                        yield value
            if data_lines:
                try:
                    value = json.loads("\n".join(data_lines))
                except ValueError:
                    value = None
                if isinstance(value, dict):
                    yield value
    except httpx.TimeoutException as exc:
        raise ProviderFailure(
            FailureCategory.NETWORK_TIMEOUT,
            f"{provider}: request timed out; completion status is uncertain.",
        ) from exc
    except httpx.TransportError as exc:
        raise ProviderFailure(
            FailureCategory.OUTAGE, f"{provider}: network is unavailable."
        ) from exc


class HttpProvider:
    provider = ""
    default_base_url = ""

    def __init__(self, client: httpx.Client | None = None) -> None:
        self.client = client or httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0))

    def _headers(self, api_key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    def _request(
        self,
        method: str,
        url: str,
        api_key: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        safe_headers = self._headers(api_key)
        if headers:
            safe_headers.update(headers)
        try:
            response = self.client.request(
                method, url, headers=safe_headers, json=json_body, params=params
            )
        except httpx.TimeoutException as exc:
            raise ProviderFailure(
                FailureCategory.NETWORK_TIMEOUT,
                f"{self.provider}: request timed out; completion status is uncertain.",
            ) from exc
        except httpx.TransportError as exc:
            raise ProviderFailure(
                FailureCategory.OUTAGE, f"{self.provider}: network is unavailable."
            ) from exc
        if not response.is_success:
            raise classify_error(self.provider, response)
        try:
            value = response.json()
        except (ValueError, json.JSONDecodeError) as exc:
            raise ProviderFailure(
                FailureCategory.UNKNOWN, f"{self.provider}: provider returned invalid JSON."
            ) from exc
        if not isinstance(value, dict):
            raise ProviderFailure(
                FailureCategory.UNKNOWN, f"{self.provider}: provider returned invalid JSON."
            )
        return value

    def list_models(self, api_key: str, *, base_url: str | None = None) -> tuple[ModelInfo, ...]:
        url = f"{(base_url or self.default_base_url).rstrip('/')}/models"
        return normalize_models(self.provider, self._request("GET", url, api_key))

    def generate(
        self, api_key: str, request: GenerationRequest, *, base_url: str | None = None
    ) -> ProviderResponse:
        raise NotImplementedError

    def stream(
        self, api_key: str, request: GenerationRequest, *, base_url: str | None = None
    ) -> Iterator[str]:
        raise NotImplementedError

    def health(self, api_key: str, *, base_url: str | None = None) -> bool:
        try:
            self.list_models(api_key, base_url=base_url)
        except ProviderFailure:
            return False
        return True


def _openai_response(
    provider: str, request: GenerationRequest, payload: dict[str, Any]
) -> ProviderResponse:
    choices = payload.get("choices", [])
    choice = choices[0] if isinstance(choices, list) and choices else {}
    message = choice.get("message", {}) if isinstance(choice, dict) else {}
    usage = payload.get("usage", {})
    usage = usage if isinstance(usage, dict) else {}
    return ProviderResponse(
        text=_text_content(message.get("content", "")),
        provider=provider,
        model=str(payload.get("model", request.model)),
        usage=TokenUsage(
            _as_int(usage.get("prompt_tokens")), _as_int(usage.get("completion_tokens"))
        ),
        finish_reason=choice.get("finish_reason") if isinstance(choice, dict) else None,
    )


def _text_content(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(
            str(part.get("text", ""))
            for part in value
            if isinstance(part, dict) and part.get("type") == "text"
        )
    return ""


def _structured_compatible(request: GenerationRequest) -> dict[str, Any] | None:
    if request.structured_schema is None:
        return None
    return {
        "type": "json_schema",
        "json_schema": {"name": "response", "strict": True, "schema": request.structured_schema},
    }


def _openai_stream(
    provider: str,
    client: httpx.Client,
    url: str,
    headers: dict[str, str],
    body: dict[str, Any],
) -> Iterator[ProviderStreamChunk]:
    body["stream"] = True
    request = client.build_request("POST", url, headers=headers, json=body)
    for event in decode_sse(client, request, provider):
        choices = event.get("choices", [])
        choice = choices[0] if choices and isinstance(choices[0], dict) else {}
        delta = choice.get("delta", {})
        text = delta.get("content") if isinstance(delta, dict) else None
        usage = event.get("usage")
        normalized_usage = None
        if isinstance(usage, dict):
            normalized_usage = TokenUsage(
                _as_int(usage.get("prompt_tokens")), _as_int(usage.get("completion_tokens"))
            )
        finish = choice.get("finish_reason")
        if isinstance(text, str) or normalized_usage is not None:
            yield ProviderStreamChunk(
                text if isinstance(text, str) else "", normalized_usage, finish
            )
