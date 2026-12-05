"""Atomic JSON checkpoints for completed local workflow stages."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from studynotes.ai.contracts import ProviderResponse, TokenUsage


@dataclass(frozen=True)
class StageCheckpoint:
    stage: str
    input_fingerprint: str
    schema_version: int
    text: str
    provider: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    duration_seconds: float

    def response(self) -> ProviderResponse:
        return ProviderResponse(
            self.text,
            self.provider,
            self.model,
            TokenUsage(self.input_tokens, self.output_tokens),
            duration_seconds=self.duration_seconds,
        )


class CheckpointStore:
    def __init__(self, directory: Path | str = "output/reports/checkpoints") -> None:
        self.directory = Path(directory).expanduser().resolve()

    def path_for(self, run_id: str) -> Path:
        leaf = run_id.replace("\\", "/").split("/")[-1]
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", leaf).strip("._") or "run"
        return (self.directory / f"{safe}.json").resolve()

    def get(
        self, run_id: str, stage: str, fingerprint: str, schema_version: int = 1
    ) -> StageCheckpoint | None:
        value = self._load(run_id)
        row = value.get("stages", {}).get(stage) if value else None
        if not isinstance(row, dict):
            return None
        if (
            row.get("input_fingerprint") != fingerprint
            or row.get("schema_version") != schema_version
        ):
            return None
        try:
            return StageCheckpoint(**row)
        except TypeError:
            return None

    def save(self, run_id: str, checkpoint: StageCheckpoint) -> None:
        path = self.path_for(run_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        value = self._load(run_id) or {"version": 1, "stages": {}}
        value.setdefault("stages", {})[checkpoint.stage] = asdict(checkpoint)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")
        temporary.replace(path)

    def _load(self, run_id: str) -> dict[str, Any] | None:
        path = self.path_for(run_id)
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return value if isinstance(value, dict) and value.get("version") == 1 else None


def fingerprint_request(request: Any, *, route_context: str | None = None) -> str:
    messages = []
    for message in request.messages:
        if isinstance(message.content, str):
            content: Any = message.content
        else:
            content = []
            for part in message.content:
                if hasattr(part, "text"):
                    content.append({"type": "text", "text": part.text})
                elif hasattr(part, "data"):
                    content.append(
                        {
                            "type": "image",
                            "media_type": part.media_type,
                            "sha256": hashlib.sha256(part.data).hexdigest(),
                        }
                    )
        messages.append({"role": message.role, "content": content})
    data = {
        "model": request.model,
        "messages": messages,
        "required_capabilities": sorted(request.required_capabilities),
        "max_output_tokens": request.max_output_tokens,
        "estimated_input_tokens": request.estimated_input_tokens,
        "temperature": request.temperature,
        "structured_schema": request.structured_schema,
        "stream": request.stream,
        "route_context": route_context,
    }
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
