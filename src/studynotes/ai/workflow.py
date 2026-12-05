"""Generic local stage runner with checkpoint-based resume."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace

from studynotes.ai.checkpoints.manager import CheckpointStore, StageCheckpoint, fingerprint_request
from studynotes.ai.contracts import GenerationRequest, ProviderResponse


@dataclass(frozen=True)
class StageSpec:
    name: str
    request: GenerationRequest | Callable[[Mapping[str, ProviderResponse]], GenerationRequest]
    schema_version: int = 1


class WorkflowRunner:
    def __init__(self, router, checkpoints: CheckpointStore | None = None) -> None:
        self.router = router
        self.checkpoints = checkpoints or CheckpointStore()

    def run(self, run_id: str, stages: Sequence[StageSpec]) -> tuple[ProviderResponse, ...]:
        outputs: dict[str, ProviderResponse] = {}
        ordered: list[ProviderResponse] = []
        for stage in stages:
            request = stage.request(outputs) if callable(stage.request) else stage.request
            request = replace(request, run_id=run_id, stage=stage.name)
            route_context = (
                self.router.routing_fingerprint()
                if hasattr(self.router, "routing_fingerprint")
                else None
            )
            fingerprint = fingerprint_request(request, route_context=route_context)
            cached = self.checkpoints.get(run_id, stage.name, fingerprint, stage.schema_version)
            if cached is not None:
                response = cached.response()
            else:
                response = self.router.execute(request)
                self.checkpoints.save(
                    run_id,
                    StageCheckpoint(
                        stage.name,
                        fingerprint,
                        stage.schema_version,
                        response.text,
                        response.provider,
                        response.model,
                        response.usage.input_tokens,
                        response.usage.output_tokens,
                        response.duration_seconds,
                    ),
                )
            outputs[stage.name] = response
            ordered.append(response)
        return tuple(ordered)
