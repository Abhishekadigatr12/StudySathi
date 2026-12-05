import base64
import json

import httpx
import pytest

from studynotes.ai.contracts import (
    FailureCategory,
    GenerationRequest,
    ImagePart,
    Message,
    ProviderFailure,
    TextPart,
)
from studynotes.ai.providers.adapters import create_provider_adapter


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize(
    ("provider", "base_url", "expected_path"),
    [
        ("freemodel", "https://freemodel.in/v1", "/v1/chat/completions"),
        ("openai", None, "/v1/chat/completions"),
        ("groq", None, "/openai/v1/chat/completions"),
        ("openrouter", None, "/api/v1/chat/completions"),
    ],
)
def test_openai_compatible_providers_normalize_generation(provider, base_url, expected_path):
    observed = {}

    def handler(request):
        observed["path"] = request.url.path
        observed["auth"] = request.headers.get("authorization")
        observed["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "model-x",
                "choices": [{"message": {"content": "answer"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 4, "completion_tokens": 2},
            },
        )

    adapter = create_provider_adapter(provider, client=_client(handler))
    response = adapter.generate(
        "synthetic-key",
        GenerationRequest("model-x", (Message("user", "question"),)),
        base_url=base_url,
    )

    assert observed["path"] == expected_path
    assert observed["auth"] == "Bearer synthetic-key"
    assert observed["body"]["model"] == "model-x"
    assert response.text == "answer"
    assert response.usage.input_tokens == 4
    assert response.usage.output_tokens == 2


def test_freemodel_uses_documented_models_endpoint_and_parses_catalog():
    def handler(request):
        assert request.url == "https://freemodel.in/v1/models"
        assert request.headers["authorization"] == "Bearer synthetic-key"
        return httpx.Response(
            200,
            json={"data": [{"id": "fm-vision", "context_length": 32000, "pricing": {}}]},
        )

    models = create_provider_adapter("freemodel", client=_client(handler)).list_models(
        "synthetic-key", base_url="https://freemodel.in/v1"
    )

    assert models[0].model_id == "fm-vision"
    assert models[0].capabilities.context_window == 32000
    assert "image_input" not in models[0].capabilities.input_modalities


def test_openai_compatible_image_input_is_encoded_without_losing_media_type():
    observed = {}

    def handler(request):
        observed["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "seen"}}], "usage": {}},
        )

    adapter = create_provider_adapter("openai", client=_client(handler))
    adapter.generate(
        "synthetic-key",
        GenerationRequest(
            "vision-model",
            (Message("user", (TextPart("describe"), ImagePart(b"png-bytes", "image/png"))),),
            frozenset({"text_input", "text_output", "image_input"}),
        ),
    )

    image_url = observed["body"]["messages"][0]["content"][1]["image_url"]["url"]
    assert image_url == "data:image/png;base64," + base64.b64encode(b"png-bytes").decode()


@pytest.mark.parametrize(
    ("provider", "expected_path"),
    [("gemini", "/v1beta/models/gemini-test:generateContent"), ("anthropic", "/v1/messages")],
)
def test_native_adapters_translate_requests_and_responses(provider, expected_path):
    observed = {}

    def handler(request):
        observed["path"] = request.url.path
        observed["headers"] = request.headers
        observed["body"] = json.loads(request.content)
        if provider == "gemini":
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": "answer"}]}}],
                    "usageMetadata": {"promptTokenCount": 3, "candidatesTokenCount": 2},
                },
            )
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": "answer"}],
                "usage": {"input_tokens": 3, "output_tokens": 2},
            },
        )

    response = create_provider_adapter(provider, client=_client(handler)).generate(
        "synthetic-key",
        GenerationRequest(
            "gemini-test" if provider == "gemini" else "claude-test", (Message("user", "question"),)
        ),
    )

    assert observed["path"] == expected_path
    assert response.text == "answer"
    assert response.usage.input_tokens == 3
    if provider == "gemini":
        assert observed["headers"]["x-goog-api-key"] == "synthetic-key"
        assert observed["body"]["contents"][0]["role"] == "user"
    else:
        assert observed["headers"]["x-api-key"] == "synthetic-key"
        assert observed["headers"]["anthropic-version"]
        assert observed["body"]["messages"][0]["role"] == "user"


def test_error_classification_distinguishes_quota_and_honors_retry_after():
    def quota_handler(_request):
        return httpx.Response(
            429,
            headers={"Retry-After": "5"},
            json={"error": {"code": "insufficient_quota", "message": "do not expose"}},
        )

    adapter = create_provider_adapter("openai", client=_client(quota_handler))
    with pytest.raises(ProviderFailure) as caught:
        adapter.generate("synthetic-key", GenerationRequest("model", (Message("user", "x"),)))

    assert caught.value.category is FailureCategory.QUOTA_EXHAUSTED
    assert caught.value.retry_after == 5
    assert "do not expose" not in str(caught.value)


def test_freemodel_billing_error_and_retry_after_milliseconds_are_normalized():
    def handler(_request):
        return httpx.Response(
            429,
            headers={"retry-after-ms": "2500"},
            json={"type": "error", "error": {"type": "rate_limit_error", "message": "private"}},
        )

    adapter = create_provider_adapter("freemodel", client=_client(handler))
    with pytest.raises(ProviderFailure) as caught:
        adapter.generate(
            "synthetic-key",
            GenerationRequest("fm-model", (Message("user", "x"),)),
        )

    assert caught.value.category is FailureCategory.RATE_LIMIT
    assert caught.value.retry_after == 2.5
    assert "private" not in str(caught.value)


def test_model_not_found_is_distinguished_from_malformed_request():
    def handler(_request):
        return httpx.Response(404, json={"error": {"code": "model_not_found"}})

    with pytest.raises(ProviderFailure) as caught:
        create_provider_adapter("openai", client=_client(handler)).generate(
            "synthetic-key", GenerationRequest("missing-model", (Message("user", "x"),))
        )

    assert caught.value.category is FailureCategory.UNSUPPORTED


def test_streaming_openai_usage_chunk_is_normalized():
    def handler(_request):
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=b'data: {"choices":[],"usage":{"prompt_tokens":7,"completion_tokens":3}}\n\n',
        )

    chunks = list(
        create_provider_adapter("openai", client=_client(handler)).stream(
            "synthetic-key", GenerationRequest("model", (Message("user", "x"),))
        )
    )

    assert chunks[0].usage.input_tokens == 7
    assert chunks[0].usage.output_tokens == 3


@pytest.mark.parametrize("provider", ["openai", "freemodel", "groq", "openrouter"])
def test_openai_compatible_streaming_returns_text_deltas(provider):
    def handler(_request):
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=(
                b'data: {"choices":[{"delta":{"content":"A"}}]}\n\n'
                b'data: {"choices":[{"delta":{"content":"B"}}]}\n\n'
                b"data: [DONE]\n\n"
            ),
        )

    adapter = create_provider_adapter(provider, client=_client(handler))

    chunks = list(
        adapter.stream("synthetic-key", GenerationRequest("model", (Message("user", "x"),)))
    )

    assert [chunk.text for chunk in chunks] == ["A", "B"]


@pytest.mark.parametrize("provider", ["gemini", "anthropic"])
def test_native_adapters_stream_text_deltas(provider):
    if provider == "gemini":
        first = {"candidates": [{"content": {"parts": [{"text": "A"}]}}]}
        second = {"candidates": [{"content": {"parts": [{"text": "B"}]}}]}
    else:
        first = {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "A"}}
        second = {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "B"}}

    def handler(_request):
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=(
                f"data: {json.dumps(first)}\n\n".encode()
                + f"data: {json.dumps(second)}\n\n".encode()
            ),
        )

    model = "gemini-test" if provider == "gemini" else "claude-test"
    chunks = list(
        create_provider_adapter(provider, client=_client(handler)).stream(
            "synthetic-key", GenerationRequest(model, (Message("user", "x"),))
        )
    )

    assert [chunk.text for chunk in chunks] == ["A", "B"]


@pytest.mark.parametrize("provider", ["openai", "gemini", "anthropic"])
def test_structured_output_schema_uses_provider_request_shape(provider):
    observed = {}

    def handler(request):
        observed["body"] = json.loads(request.content)
        if provider == "openai":
            return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})
        if provider == "gemini":
            return httpx.Response(
                200, json={"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}
            )
        return httpx.Response(200, json={"content": [{"type": "text", "text": "{}"}], "usage": {}})

    adapter = create_provider_adapter(provider, client=_client(handler))
    model = {"openai": "openai-test", "gemini": "gemini-test", "anthropic": "claude-test"}[provider]
    adapter.generate(
        "synthetic-key",
        GenerationRequest(
            model,
            (Message("user", "return JSON"),),
            required_capabilities=frozenset({"text_input", "text_output", "structured_output"}),
            structured_schema={"type": "object", "properties": {"ok": {"type": "boolean"}}},
        ),
    )

    if provider == "openai":
        assert observed["body"]["response_format"]["type"] == "json_schema"
    elif provider == "gemini":
        assert observed["body"]["generationConfig"]["responseMimeType"] == "application/json"
    else:
        assert observed["body"]["output_config"]["format"]["type"] == "json_schema"
