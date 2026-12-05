from studynotes.ai.contracts import ModelCapabilities, ModelInfo
from studynotes.ai.providers.base import normalize_models
from studynotes.ai.routing.capabilities import CapabilityRegistry


def test_freemodel_catalog_maps_per_thousand_pricing_and_model_flags():
    [model] = normalize_models(
        "freemodel",
        {
            "data": [
                {
                    "id": "fm-model",
                    "type": "chat",
                    "context_window": 1_000_000,
                    "pricing": {"input_per_1k": 0.0001, "output_per_1k": 0.0005},
                    "capabilities": ["streaming", "tools", "vision"],
                }
            ]
        },
    )

    assert model.capabilities.input_modalities == frozenset({"text_input", "image_input"})
    assert model.capabilities.output_modalities == frozenset({"text_output"})
    assert model.capabilities.streaming is True
    assert model.capabilities.tool_calling is True
    assert model.capabilities.context_window == 1_000_000
    assert model.capabilities.costs.input_per_million == 0.1
    assert model.capabilities.costs.output_per_million == 0.5


def test_openrouter_catalog_maps_token_prices_and_never_assumes_unknown_capabilities():
    [model] = normalize_models(
        "openrouter",
        {
            "data": [
                {
                    "id": "vendor/model",
                    "architecture": {
                        "input_modalities": ["text", "image"],
                        "output_modalities": ["text"],
                    },
                    "supported_parameters": ["response_format", "tools"],
                    "context_length": 32000,
                    "pricing": {"prompt": "0.000002", "completion": "0.000006"},
                }
            ]
        },
    )

    assert model.capabilities.input_modalities == frozenset({"text_input", "image_input"})
    assert model.capabilities.structured_output is True
    assert model.capabilities.tool_calling is True
    assert model.capabilities.costs.input_per_million == 2
    assert model.capabilities.costs.output_per_million == 6
    assert not model.capabilities.supports(frozenset({"audio_input"}))


def test_manual_capability_override_fills_missing_provider_metadata():
    registry = CapabilityRegistry(
        {
            ("openai", "text-model"): ModelCapabilities(
                input_modalities=frozenset({"text_input"}),
                output_modalities=frozenset({"text_output"}),
                context_window=8000,
            )
        }
    )
    registry.register(ModelInfo("openai", "text-model", ModelCapabilities()))

    model = registry.get("openai", "text-model")

    assert model.capabilities.supports(frozenset({"text_input", "text_output"}))
    assert not model.capabilities.supports(frozenset({"image_input"}))
