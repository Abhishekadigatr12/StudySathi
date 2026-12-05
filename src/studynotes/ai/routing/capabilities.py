"""Model capability registry; unknown required capabilities fail closed."""

from __future__ import annotations

import hashlib
import json

from studynotes.ai.contracts import ModelCapabilities, ModelInfo


class CapabilityRegistry:
    def __init__(self, overrides: dict[tuple[str, str], ModelCapabilities] | None = None) -> None:
        self._models: dict[tuple[str, str], ModelInfo] = {}
        self._overrides = overrides or {}

    def register(self, model: ModelInfo) -> None:
        key = (model.provider, model.model_id)
        override = self._overrides.get(key)
        if override is not None:
            model = ModelInfo(model.provider, model.model_id, _merge(override, model.capabilities))
        self._models[key] = model

    def get(self, provider: str, model_id: str) -> ModelInfo | None:
        model = self._models.get((provider, model_id))
        override = self._overrides.get((provider, model_id))
        if model is None and override is not None:
            model = ModelInfo(provider, model_id, override)
            self._models[(provider, model_id)] = model
        elif model is not None and override is not None:
            model = ModelInfo(
                provider, model_id, _merge(override, model.capabilities), model.metadata
            )
            self._models[(provider, model_id)] = model
        return model

    def fingerprint(self) -> str:
        entries = []
        for (provider, model_id), capabilities in sorted(self._overrides.items()):
            entries.append(
                {
                    "provider": provider,
                    "model": model_id,
                    "input": sorted(capabilities.input_modalities),
                    "output": sorted(capabilities.output_modalities),
                    "structured_output": capabilities.structured_output,
                    "tool_calling": capabilities.tool_calling,
                    "streaming": capabilities.streaming,
                    "audio_transcription": capabilities.audio_transcription,
                    "quality_tier": capabilities.quality_tier,
                    "context_window": capabilities.context_window,
                    "max_output_tokens": capabilities.max_output_tokens,
                    "input_price": capabilities.costs.input_per_million,
                    "output_price": capabilities.costs.output_per_million,
                    "price_timestamp": capabilities.costs.observed_at,
                }
            )
        payload = json.dumps(entries, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()


def _merge(primary: ModelCapabilities, discovered: ModelCapabilities) -> ModelCapabilities:
    return ModelCapabilities(
        input_modalities=primary.input_modalities or discovered.input_modalities,
        output_modalities=primary.output_modalities or discovered.output_modalities,
        structured_output=(
            primary.structured_output
            if primary.structured_output is not None
            else discovered.structured_output
        ),
        tool_calling=primary.tool_calling
        if primary.tool_calling is not None
        else discovered.tool_calling,
        streaming=primary.streaming if primary.streaming is not None else discovered.streaming,
        audio_transcription=(
            primary.audio_transcription
            if primary.audio_transcription is not None
            else discovered.audio_transcription
        ),
        quality_tier=primary.quality_tier
        if primary.quality_tier is not None
        else discovered.quality_tier,
        context_window=primary.context_window or discovered.context_window,
        max_output_tokens=primary.max_output_tokens or discovered.max_output_tokens,
        costs=primary.costs
        if primary.costs.input_per_million is not None
        or primary.costs.output_per_million is not None
        else discovered.costs,
    )
